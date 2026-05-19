package com.example.asr.worker.workflow;

import com.example.asr.worker.activities.AnalysisActivities;
import com.example.asr.worker.model.WorkflowJobStatus;
import io.temporal.activity.ActivityOptions;
import io.temporal.common.RetryOptions;
import io.temporal.spring.boot.WorkflowImpl;
import io.temporal.workflow.Async;
import io.temporal.workflow.Promise;
import io.temporal.workflow.Workflow;
import org.slf4j.Logger;

import java.time.Duration;
import java.util.ArrayList;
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

            // 2. Topic extraction
            currentStep = "TOPIC_ANALYSIS";
            progressPercent = 35;
            analysisActivities.extractTopics(jobId, refinedKey, bucket);
            analysisActivities.translateTopicsToEnglish(jobId, bucket);

            // 3. Summarize
            currentStep = "SUMMARIZING";
            progressPercent = 55;
            analysisActivities.summarizeMalay(jobId, refinedKey, bucket);
            progressPercent = 60;
            analysisActivities.translateSummariesToEnglish(jobId, bucket);

            // 3. Thematic Analysis
            currentStep = "THEMATIC_ANALYSIS";
            progressPercent = 80;
            analysisActivities.analyzeThemesMalay(jobId, refinedKey, bucket);
            progressPercent = 95;
            analysisActivities.translateThemesToEnglish(jobId, bucket);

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
