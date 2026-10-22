package com.example.asr.worker.activities;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.minio.MinioClient;
import io.temporal.spring.boot.ActivityImpl;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

@Component("analysisActivitiesImpl")
@ActivityImpl(workers = { "asrWorker" })
public class AnalysisActivitiesImpl implements AnalysisActivities {

    private static final Logger logger = LoggerFactory.getLogger(AnalysisActivitiesImpl.class);

    private final MinioClient minioClient;
    private final String bucket;
    private final String minioUrl;
    private final String minioAccessKey;
    private final String minioSecretKey;
    private final String ollamaHost;
    private final String ollamaModel;
    private final String pythonExecutable;
    private final String summarizeScriptPath;
    private final String translateSummaryScriptPath;
    private final String thematicScriptPath;
    private final String translateThematicScriptPath;
    private final String topicScriptPath;
    private final String translateTopicScriptPath;
    private final String refineScriptPath;
    private final String chunkTranscriptScriptPath;
    private final String mergeTopicsScriptPath;
    private final String mergeSummariesScriptPath;
    private final String finalizeSummaryScriptPath;
    private final String mergeThemesScriptPath;
    private final ObjectMapper objectMapper;
    private final Path workingDir;

    public AnalysisActivitiesImpl(MinioClient minioClient,
            @Value("${app.minio.bucket}") String bucket,
            @Value("${app.minio.url}") String minioUrl,
            @Value("${app.minio.access-key}") String minioAccessKey,
            @Value("${app.minio.secret-key}") String minioSecretKey,
            ObjectMapper objectMapper,
            @Value("${app.ollama.host}") String ollamaHost,
            @Value("${app.ollama.model}") String ollamaModel,
            @Value("${app.tools.python-executable:python}") String pythonExecutable,
            @Value("${app.tools.summarize-script-path}") String summarizeScriptPath,
            @Value("${app.tools.translate-summary-script-path}") String translateSummaryScriptPath,
            @Value("${app.tools.thematic-script-path}") String thematicScriptPath,
            @Value("${app.tools.translate-thematic-script-path}") String translateThematicScriptPath,
            @Value("${app.tools.topic-script-path}") String topicScriptPath,
            @Value("${app.tools.translate-topic-script-path}") String translateTopicScriptPath,
            @Value("${app.tools.refine-script-path}") String refineScriptPath,
            @Value("${app.tools.chunk-transcript-script-path}") String chunkTranscriptScriptPath,
            @Value("${app.tools.merge-topics-script-path}") String mergeTopicsScriptPath,
            @Value("${app.tools.merge-summaries-script-path}") String mergeSummariesScriptPath,
            @Value("${app.tools.finalize-summary-script-path}") String finalizeSummaryScriptPath,
            @Value("${app.tools.merge-themes-script-path}") String mergeThemesScriptPath,
            @Value("${app.tools.working-dir}") String workingDir) {
        this.minioClient = minioClient;
        this.bucket = bucket;
        this.minioUrl = minioUrl;
        this.minioAccessKey = minioAccessKey;
        this.minioSecretKey = minioSecretKey;
        this.objectMapper = objectMapper;
        this.ollamaHost = ollamaHost;
        this.ollamaModel = ollamaModel;
        this.pythonExecutable = Path.of(pythonExecutable).toAbsolutePath().toString();
        this.summarizeScriptPath = Path.of(summarizeScriptPath).toAbsolutePath().toString();
        this.translateSummaryScriptPath = Path.of(translateSummaryScriptPath).toAbsolutePath().toString();
        this.thematicScriptPath = Path.of(thematicScriptPath).toAbsolutePath().toString();
        this.translateThematicScriptPath = Path.of(translateThematicScriptPath).toAbsolutePath().toString();
        this.topicScriptPath = Path.of(topicScriptPath).toAbsolutePath().toString();
        this.translateTopicScriptPath = Path.of(translateTopicScriptPath).toAbsolutePath().toString();
        this.refineScriptPath = Path.of(refineScriptPath).toAbsolutePath().toString();
        this.chunkTranscriptScriptPath = Path.of(chunkTranscriptScriptPath).toAbsolutePath().toString();
        this.mergeTopicsScriptPath = Path.of(mergeTopicsScriptPath).toAbsolutePath().toString();
        this.mergeSummariesScriptPath = Path.of(mergeSummariesScriptPath).toAbsolutePath().toString();
        this.finalizeSummaryScriptPath = Path.of(finalizeSummaryScriptPath).toAbsolutePath().toString();
        this.mergeThemesScriptPath = Path.of(mergeThemesScriptPath).toAbsolutePath().toString();
        this.workingDir = Path.of(workingDir).toAbsolutePath().normalize();
    }

    @Override
    public String summarizeMalay(String jobId, String transcriptKey, String bucket) {
        List<String> command = createBaseCommand(summarizeScriptPath, jobId, transcriptKey, null, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String translateSummariesToEnglish(String jobId, String bucket) {
        List<String> command = createTranslationCommand(translateSummaryScriptPath, jobId, bucket);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String analyzeThemesMalay(String jobId, String transcriptKey, String bucket) {
        List<String> command = createBaseCommand(thematicScriptPath, jobId, transcriptKey, null, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String translateThemesToEnglish(String jobId, String bucket) {
        List<String> command = createTranslationCommand(translateThematicScriptPath, jobId, bucket);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String translateTopicsToEnglish(String jobId, String bucket) {
        List<String> command = createTranslationCommand(translateTopicScriptPath, jobId, bucket);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String refineSpeakers(String jobId, String transcriptKey, String bucket) {
        List<String> command = createBaseCommand(refineScriptPath, jobId, transcriptKey, null, bucket);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            return transcriptKey;
        }
    }

    @Override
    public String extractTopics(String jobId, String transcriptKey, String bucket) {
        List<String> command = createBaseCommand(topicScriptPath, jobId, transcriptKey, null, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    // --- Chunked analysis pipeline ---

    @Override
    public List<String> chunkTranscript(String jobId, String transcriptKey, String bucket) {
        logger.info("Chunking transcript for job {}: {}", jobId, transcriptKey);
        List<String> command = createBaseCommand(chunkTranscriptScriptPath, jobId, transcriptKey, null, bucket);
        try {
            String output = runCommand(command, workingDir);
            return objectMapper.readValue(output, new TypeReference<List<String>>() {});
        } catch (Exception e) {
            throw new RuntimeException("Failed to chunk transcript", e);
        }
    }

    @Override
    public String extractTopicsChunk(String jobId, String chunkKey, String bucket) {
        List<String> command = createBaseCommand(topicScriptPath, jobId, null, chunkKey, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String mergeTopics(String jobId, String bucket) {
        List<String> command = createBaseCommand(mergeTopicsScriptPath, jobId, null, null, bucket);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String summarizeChunk(String jobId, String chunkKey, String bucket) {
        List<String> command = createBaseCommand(summarizeScriptPath, jobId, null, chunkKey, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String mergeSummaries(String jobId, String bucket) {
        List<String> command = createBaseCommand(mergeSummariesScriptPath, jobId, null, null, bucket);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String finalizeSummary(String jobId, String bucket) {
        List<String> command = createBaseCommand(finalizeSummaryScriptPath, jobId, null, null, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String analyzeThemesChunk(String jobId, String chunkKey, String bucket) {
        List<String> command = createBaseCommand(thematicScriptPath, jobId, null, chunkKey, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    @Override
    public String mergeThemes(String jobId, String bucket) {
        List<String> command = createBaseCommand(mergeThemesScriptPath, jobId, null, null, bucket);
        try {
            return runCommand(command, workingDir);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private List<String> createBaseCommand(String script, String jobId, String transcriptKey, String chunkKey, String bucket) {
        List<String> command = new ArrayList<>();
        command.add(pythonExecutable);
        command.add(script);
        command.add("--job-id");
        command.add(jobId);
        if (transcriptKey != null) {
            command.add("--transcript-key");
            command.add(transcriptKey);
        }
        if (chunkKey != null) {
            command.add("--chunk-key");
            command.add(chunkKey);
        }
        command.add("--minio-url");
        command.add(minioUrl);
        command.add("--minio-access-key");
        command.add(minioAccessKey);
        command.add("--minio-secret-key");
        command.add(minioSecretKey);
        command.add("--minio-bucket");
        command.add(bucket);
        return command;
    }

    private List<String> createTranslationCommand(String script, String jobId, String bucket) {
        List<String> command = createBaseCommand(script, jobId, null, null, bucket);
        command.add("--ollama-host");
        command.add(ollamaHost);
        command.add("--ollama-model");
        command.add(ollamaModel);
        return command;
    }

    private String runCommand(List<String> command, Path workDir) throws Exception {
        ProcessBuilder processBuilder = new ProcessBuilder(command);
        processBuilder.directory(workDir.toFile());
        processBuilder.redirectErrorStream(true);
        Process process = processBuilder.start();
        String output;
        try (InputStream inputStream = process.getInputStream()) {
            output = new String(inputStream.readAllBytes(), StandardCharsets.UTF_8);
        }
        if (process.waitFor() != 0)
            throw new IllegalStateException(output);
        String[] lines = output.split("\\R");
        return lines[lines.length - 1].trim();
    }
}
