package com.example.asr.worker.activities;

import com.example.asr.worker.config.PythonSidecarManager;
import com.example.asr.worker.model.ArtifactPaths;
import com.example.asr.worker.model.ChunkInfo;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.minio.*;
import io.minio.messages.Item;
import io.temporal.spring.boot.ActivityImpl;
import jakarta.annotation.PostConstruct;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Component("asrActivitiesImpl")
@ActivityImpl(workers = { "asrWorker" })
public class AsrActivitiesImpl implements AsrActivities {

    private static final Logger logger = LoggerFactory.getLogger(AsrActivitiesImpl.class);

    private final MinioClient minioClient;
    private final ObjectMapper objectMapper;
    private final String bucket;
    private final PythonSidecarManager sidecarManager;
    private final Path workingDir;

    public AsrActivitiesImpl(MinioClient minioClient,
            ObjectMapper objectMapper,
            @Value("${app.minio.bucket}") String bucket,
            PythonSidecarManager sidecarManager,
            @Value("${app.tools.working-dir}") String workingDir) {
        this.minioClient = minioClient;
        this.objectMapper = objectMapper;
        this.bucket = bucket;
        this.sidecarManager = sidecarManager;
        this.workingDir = Path.of(workingDir);
    }

    @PostConstruct
    public void ensureBucket() throws Exception {
        Files.createDirectories(workingDir);
        boolean exists = minioClient.bucketExists(BucketExistsArgs.builder().bucket(bucket).build());
        if (!exists) {
            minioClient.makeBucket(MakeBucketArgs.builder().bucket(bucket).build());
        }
    }

    @Override
    public String transcribeChunk(ChunkInfo chunkInfo, String jobId, String bucket) {
        try {
            Path jobDir = workingDir.resolve(jobId);
            Files.createDirectories(jobDir);

            Path chunkFile = jobDir.resolve("chunk-%03d.wav".formatted(chunkInfo.index()));
            if (!Files.exists(chunkFile)) {
                downloadObject(chunkInfo.chunkKey(), chunkFile, bucket);
            }

            logger.info("Transcribing chunk {} via Persistent Pipe-Worker", chunkInfo.index());

            Map<String, Object> task = new HashMap<>();
            task.put("action", "transcribe");
            task.put("audio_path", chunkFile.toAbsolutePath().toString());
            task.put("start_offset", chunkInfo.startOffset());

            JsonNode response = sidecarManager.sendTask(task);

            if (response == null || response.get("status") == null) {
                throw new RuntimeException(
                        "Transcription failed: Sidecar returned null or missing status. Raw response: "
                                + (response != null ? response.toString() : "null"));
            }

            if (!"success".equals(response.get("status").asText())) {
                String errorMsg = (response.get("message") != null) ? response.get("message").asText()
                        : "Unknown error";
                throw new RuntimeException("Transcription failed: " + errorMsg);
            }

            JsonNode segments = response.get("segments");
            if (segments == null) {
                throw new RuntimeException(
                        "Transcription failed: 'segments' field is missing in successful response. Raw response: "
                                + response.toString());
            }

            return objectMapper.writeValueAsString(segments);
        } catch (Exception e) {
            throw new RuntimeException("Failed to transcribe chunk " + chunkInfo.index(), e);
        }
    }

    @Override
    public String transcribeChunkWithDiarization(ChunkInfo chunkInfo, String diarizationJson, String jobId,
            String bucket) {
        return diarizationJson;
    }

    @Override
    public ArtifactPaths mergeOutputs(List<String> chunkTranscriptKeys, String jobId, String bucket) {
        logger.info("Merging outputs for job {}", jobId);
        try {
            List<Map<String, Object>> allSegments = new ArrayList<>();
            double lastEndTime = -1.0;

            for (String chunkKey : chunkTranscriptKeys) {
                if (chunkKey == null || "null".equals(chunkKey) || chunkKey.isEmpty()) {
                    logger.warn("Skipping invalid or null chunk key: {}", chunkKey);
                    continue;
                }
                try (InputStream is = minioClient
                        .getObject(GetObjectArgs.builder().bucket(bucket).object(chunkKey).build())) {
                    JsonNode segments = objectMapper.readTree(is);
                    if (segments.isArray()) {
                        for (JsonNode segment : segments) {
                            Map<String, Object> segMap = objectMapper.convertValue(segment, Map.class);
                            double start = ((Number) segMap.get("start")).doubleValue();
                            double end = ((Number) segMap.get("end")).doubleValue();

                            // Include segment if it extends past the overlap region
                            // (chunks overlap by 2s, so segments from the next chunk may
                            // start before lastEndTime but still contain new content)
                            if (end > lastEndTime - 0.1) {
                                segMap.put("startSeconds", start);
                                segMap.put("endSeconds", end);
                                allSegments.add(segMap);
                                if (end > lastEndTime) {
                                    lastEndTime = end;
                                }
                            }
                        }
                    }
                }
            }

            StringBuilder transcriptText = new StringBuilder();
            for (Map<String, Object> seg : allSegments) {
                transcriptText.append("%s: %s\n".formatted(seg.get("speaker"), seg.get("text")));
            }

            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("jobId", jobId);
            payload.put("createdAt", Instant.now().toString());
            payload.put("text", transcriptText.toString());
            payload.put("segments", allSegments);

            String json = objectMapper.writerWithDefaultPrettyPrinter().writeValueAsString(payload);
            String jsonKey = putObject("results/%s/transcript.json".formatted(jobId), json, "application/json", bucket);

            return new ArtifactPaths(jsonKey, jsonKey, jsonKey);
        } catch (Exception e) {
            throw new RuntimeException("Failed to merge outputs", e);
        }
    }

    @Override
    public void finalizeRefinement(String jobId, String transcriptKey, String bucket) {
        logger.info("Finalizing refinement and generating subtitles for job {}", jobId);
        try {
            InputStream is = minioClient
                    .getObject(GetObjectArgs.builder().bucket(bucket).object(transcriptKey).build());
            JsonNode data = objectMapper.readTree(is);
            JsonNode segments = data.get("segments");

            String srt = generateSrt(segments);
            putObject("results/%s/transcript.srt".formatted(jobId), srt, "text/plain", bucket);

            String vtt = generateVtt(segments);
            putObject("results/%s/transcript.vtt".formatted(jobId), vtt, "text/vtt", bucket);

        } catch (Exception e) {
            throw new RuntimeException("Failed to generate subtitles", e);
        }
    }

    private String generateSrt(JsonNode segments) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < segments.size(); i++) {
            JsonNode seg = segments.get(i);
            sb.append(i + 1).append("\n");
            sb.append(formatTimeSrt(seg.get("startSeconds").asDouble())).append(" --> ")
                    .append(formatTimeSrt(seg.get("endSeconds").asDouble())).append("\n");
            sb.append(seg.get("speaker").asText()).append(": ").append(seg.get("text").asText()).append("\n\n");
        }
        return sb.toString();
    }

    private String generateVtt(JsonNode segments) {
        StringBuilder sb = new StringBuilder("WEBVTT\n\n");
        for (JsonNode seg : segments) {
            sb.append(formatTimeVtt(seg.get("startSeconds").asDouble())).append(" --> ")
                    .append(formatTimeVtt(seg.get("endSeconds").asDouble())).append("\n");
            sb.append(seg.get("speaker").asText()).append(": ").append(seg.get("text").asText()).append("\n\n");
        }
        return sb.toString();
    }

    private String formatTimeSrt(double seconds) {
        long h = (long) seconds / 3600;
        long m = (long) (seconds % 3600) / 60;
        long s = (long) seconds % 60;
        long ms = (long) ((seconds * 1000) % 1000);
        return String.format("%02d:%02d:%02d,%03d", h, m, s, ms);
    }

    private String formatTimeVtt(double seconds) {
        long h = (long) seconds / 3600;
        long m = (long) (seconds % 3600) / 60;
        long s = (long) seconds % 60;
        long ms = (long) ((seconds * 1000) % 1000);
        return String.format("%02d:%02d:%02d.%03d", h, m, s, ms);
    }

    private void downloadObject(String objectKey, Path targetPath, String bucket) throws Exception {
        try (InputStream inputStream = minioClient.getObject(
                GetObjectArgs.builder().bucket(bucket).object(objectKey).build())) {
            Files.copy(inputStream, targetPath, StandardCopyOption.REPLACE_EXISTING);
        }
    }

    private String putObject(String objectKey, String content, String contentType, String bucket) throws Exception {
        byte[] bytes = content.getBytes(StandardCharsets.UTF_8);
        minioClient.putObject(PutObjectArgs.builder().bucket(bucket).object(objectKey)
                .stream(new ByteArrayInputStream(bytes), bytes.length, -1).contentType(contentType).build());
        return objectKey;
    }
}
