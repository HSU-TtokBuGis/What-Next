package com.amp.whatnext.expert.service;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;

import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

@Service
@RequiredArgsConstructor
public class ExpertSkillService {
    private static final byte[] EMPTY_JSON = "{}".getBytes(StandardCharsets.UTF_8);

    private final AiClient aiClient;
    private final ExpertWorkRecorder expertWorkRecorder;

    public AiResponse getSkills() {
        return aiClient.get("/api/expert/skills");
    }

    public AiResponse getJob(String jobId) {
        return aiClient.get("/api/expert/jobs/{jobId}", jobId);
    }

    public AiResponse retryJob(AuthUser authUser, String jobId) {
        AiResponse response = aiClient.postJson("/api/expert/jobs/{jobId}/retry", EMPTY_JSON, jobId);
        expertWorkRecorder.recordRetry(authUser, jobId, response);
        return response;
    }

    public AiResponse uploadVideo(
            AuthUser authUser, String skillId, String title, String equipment,
            MediaType contentType, long contentLength, InputStream video
    ) {
        Map<String, String> query = new LinkedHashMap<>();
        query.put("skill_id", skillId);
        if (title != null) {
            query.put("title", title);
        }
        if (equipment != null) {
            query.put("equipment", equipment);
        }
        AiResponse response = aiClient.postStream("/api/expert/videos", query, contentType, contentLength, video);
        expertWorkRecorder.recordUpload(authUser, response);
        return response;
    }

    public AiResponse getReview(String skillId) {
        return aiClient.get("/api/expert/skills/{id}/review", skillId);
    }

    public AiResponse editDraft(String skillId, byte[] body) {
        return aiClient.postJson("/api/expert/skills/{id}/edits", body, skillId);
    }

    public AiResponse approveDraft(String skillId, byte[] body) {
        return aiClient.postJson(AiClient.Timeout.APPROVAL, "/api/expert/skills/{id}/approve", body, skillId);
    }
}
