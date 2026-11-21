package com.amp.whatnext.performer.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

@JsonIgnoreProperties(ignoreUnknown = true)
public record AiSessionView(
        @JsonProperty("session_id") String sessionId,
        @JsonProperty("skill_id") String skillId
) {
}
