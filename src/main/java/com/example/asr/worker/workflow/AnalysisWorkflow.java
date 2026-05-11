package com.example.asr.worker.workflow;

import com.example.asr.worker.model.WorkflowJobStatus;
import io.temporal.workflow.QueryMethod;
import io.temporal.workflow.WorkflowInterface;
import io.temporal.workflow.WorkflowMethod;

@WorkflowInterface
public interface AnalysisWorkflow {
    @WorkflowMethod
    void regenerate(String jobId, String transcriptKey, String asrTaskQueue, String bucket);

    @QueryMethod
    WorkflowJobStatus getStatus();
}
