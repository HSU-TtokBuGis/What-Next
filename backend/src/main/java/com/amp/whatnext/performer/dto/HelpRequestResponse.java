package com.amp.whatnext.performer.dto;

import com.amp.whatnext.performer.entity.HelpRequest;
import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.time.ZoneId;

@JsonIgnoreProperties(ignoreUnknown = true)
public record HelpRequestResponse(
        @JsonProperty("request_id") String requestId,
        @JsonProperty("skill_id") String skillId,
        @JsonProperty("step_id") String stepId,
        String question,
        String status,
        @JsonProperty("created_at") Double createdAt,
        String answer,
        @JsonProperty("answered_at") Double answeredAt
) {
    private static final String OPEN = "open";

    public static HelpRequestResponse unansweredFrom(HelpRequest helpRequest) {
        double createdAt = helpRequest.getCreatedAt().atZone(ZoneId.systemDefault()).toEpochSecond();
        return new HelpRequestResponse(
                helpRequest.getAiRequestId(), helpRequest.getSkillId(), helpRequest.getStepId(),
                helpRequest.getQuestion(), OPEN, createdAt, null, null);
    }
}
