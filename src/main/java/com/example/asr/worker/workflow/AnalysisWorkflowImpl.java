package com.example.asr.worker.workflow;

import com.example.asr.worker.activities.AnalysisActivities;
import com.example.asr.worker.model.WorkflowJobStatus;
import io.temporal.activity.ActivityOptions;
import io.temporal.common.RetryOptions;
import io.temporal.spring.boot.WorkflowImpl;
import io.temporal.workflow.Workflow;
import org.slf4j.Logger;

import java.time.Duration;
import java.util.List;

@WorkflowImpl(workers = { "workflowWorker" })
public class AnalysisWorkflowImpl implements AnalysisWorkflow {

    private final Logger logger = Workflow.getLogger(AnalysisWorkflowImpl.class);

    private String status = "CREATED";
    private String currentStep = "INITIALIZED";
    private Integer progressPercent = 0;
    private String transcriptKey;
    private String errorMessage;

    @Override
    public void regenerate(String jobId, String transcriptKey, String asrTaskQueue, String bucket) {
        this.transcriptKey = transcriptKey;
        AnalysisActivities analysisActivities = Workflow.newActivityStub(
                AnalysisActivities.class,
                ActivityOptions.newBuilder()
                        .setTaskQueue(asrTaskQueue)
                        .setStartToCloseTimeout(Duration.ofMinutes(30))
                        .setRetryOptions(RetryOptions.newBuilder()
                                .setMaximumAttempts(3)
                                .setInitialInterval(Duration.ofSeconds(5))
                                .build())
                        .build());

        try {
            status = "PROCESSING";
            logger.info("Regenerating analysis for job {} with transcript {} in bucket {}", jobId, transcriptKey,
                    bucket);

            // 1. Refine speakers
            currentStep = "REFINING_SPEAKERS";
            progressPercent = 20;
            String refinedKey = analysisActivities.refineSpeakers(jobId, transcriptKey, bucket);
            this.transcriptKey = refinedKey;

            // 2. Chunk transcript
            currentStep = "CHUNKING_TRANSCRIPT";
            progressPercent = 25;
            List<String> chunkKeys = analysisActivities.chunkTranscript(jobId, refinedKey, bucket);

            // 3. Topics — per chunk, then merge + translate
            currentStep = "TOPIC_ANALYSIS";
            progressPercent = 35;
            for (String chunkKey : chunkKeys) {
                analysisActivities.extractTopicsChunk(jobId, chunkKey, bucket);
            }
            analysisActivities.mergeTopics(jobId, bucket);
            analysisActivities.translateTopicsToEnglish(jobId, bucket);

            // 4. Summary — per chunk, then merge + translate
            currentStep = "SUMMARIZING";
            progressPercent = 55;
            for (String chunkKey : chunkKeys) {
                analysisActivities.summarizeChunk(jobId, chunkKey, bucket);
            }
            analysisActivities.mergeSummaries(jobId, bucket);
            analysisActivities.finalizeSummary(jobId, bucket);
            analysisActivities.translateSummariesToEnglish(jobId, bucket);

            // 5. Thematic — per chunk, then merge + translate
            currentStep = "THEMATIC_ANALYSIS";
            progressPercent = 80;
            for (String chunkKey : chunkKeys) {
                analysisActivities.analyzeThemesChunk(jobId, chunkKey, bucket);
            }
            analysisActivities.mergeThemes(jobId, bucket);
            analysisActivities.translateThemesToEnglish(jobId, bucket);

            progressPercent = 100;

            status = "COMPLETED";
            currentStep = "DONE";
            progressPercent = 100;
            logger.info("Analysis regeneration completed for job {}", jobId);
        } catch (Exception e) {
            status = "FAILED";
            currentStep = "FAILED";
            errorMessage = e.getMessage();
            throw e;
        }
    }

    @Override
    public WorkflowJobStatus getStatus() {
        return new WorkflowJobStatus(
                status,
                currentStep,
                progressPercent,
                0,
                0,
                transcriptKey,
                errorMessage);
    }
}
