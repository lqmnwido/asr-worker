package com.example.asr.worker.activities;

import io.temporal.activity.ActivityInterface;
import io.temporal.activity.ActivityMethod;

@ActivityInterface
public interface AnalysisActivities {

    @ActivityMethod
    String summarizeMalay(String jobId, String transcriptKey, String bucket);

    @ActivityMethod
    String translateSummariesToEnglish(String jobId, String bucket);

    @ActivityMethod
    String analyzeThemesMalay(String jobId, String transcriptKey, String bucket);

    @ActivityMethod
    String translateThemesToEnglish(String jobId, String bucket);

    @ActivityMethod
    String extractTopics(String jobId, String transcriptKey, String bucket);

    @ActivityMethod
    String translateTopicsToEnglish(String jobId, String bucket);

    @ActivityMethod
    String refineSpeakers(String jobId, String transcriptKey, String bucket);
}
