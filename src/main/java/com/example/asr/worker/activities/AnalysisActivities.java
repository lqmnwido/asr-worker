package com.example.asr.worker.activities;

import io.temporal.activity.ActivityInterface;
import io.temporal.activity.ActivityMethod;

import java.util.List;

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

    // --- Chunked analysis pipeline ---

    @ActivityMethod
    List<String> chunkTranscript(String jobId, String transcriptKey, String bucket);

    @ActivityMethod
    String extractTopicsChunk(String jobId, String chunkKey, String bucket);

    @ActivityMethod
    String mergeTopics(String jobId, String bucket);

    @ActivityMethod
    String summarizeChunk(String jobId, String chunkKey, String bucket);

    @ActivityMethod
    String mergeSummaries(String jobId, String bucket);

    @ActivityMethod
    String finalizeSummary(String jobId, String bucket);

    @ActivityMethod
    String analyzeThemesChunk(String jobId, String chunkKey, String bucket);

    @ActivityMethod
    String mergeThemes(String jobId, String bucket);
}
