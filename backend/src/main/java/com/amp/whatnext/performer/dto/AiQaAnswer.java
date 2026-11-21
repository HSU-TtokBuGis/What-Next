package com.amp.whatnext.performer.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

@JsonIgnoreProperties(ignoreUnknown = true)
public record AiQaAnswer(
        String status,
        @JsonProperty("request_id") String requestId,
        @JsonProperty("skill_id") String skillId,
        @JsonProperty("step_id") String stepId,
        String question
) {
    private static final String NEEDS_EXPERT = "NEEDS_EXPERT";

    public boolean isEscalated() {
        return NEEDS_EXPERT.equals(status) && requestId != null;
    }
}
