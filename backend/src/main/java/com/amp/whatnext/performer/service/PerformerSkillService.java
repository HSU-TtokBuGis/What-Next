package com.amp.whatnext.performer.service;

import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class PerformerSkillService {
    private final AiClient aiClient;

    public AiResponse getSkills() {
        return aiClient.get("/api/skills");
    }

    public AiResponse getSkill(String skillId) {
        return aiClient.get("/api/skills/{skillId}", skillId);
    }

    public AiResponse getStep(String skillId, String stepId) {
        return aiClient.get("/api/skills/{skillId}/steps/{stepId}", skillId, stepId);
    }

    public AiResponse recognize(byte[] frame) {
        return aiClient.postJson("/api/recognize", frame);
    }
}
