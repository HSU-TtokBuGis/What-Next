package com.amp.whatnext.expert.service;

import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class ExpertHelpRequestService {
    private final AiClient aiClient;

    public AiResponse getOpenRequests() {
        return aiClient.get("/api/expert/requests");
    }

    public AiResponse getAllRequests() {
        return aiClient.get("/api/expert/requests/all");
    }

    public AiResponse answerRequest(String requestId, byte[] body) {
        return aiClient.postJson("/api/expert/requests/{rid}/answer", body, requestId);
    }
}
