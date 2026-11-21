package com.amp.whatnext.expert.service;

import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class ExpertUploadService {
    private final AiClient aiClient;

    public AiResponse startUpload(byte[] body) {
        return aiClient.postJson("/api/expert/uploads", body);
    }
}
