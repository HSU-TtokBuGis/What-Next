package com.amp.whatnext.expert.service;

import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class ExpertSkillService {
    private final AiClient aiClient;

    public AiResponse getSkills() {
        return aiClient.get("/api/expert/skills");
    }
}
