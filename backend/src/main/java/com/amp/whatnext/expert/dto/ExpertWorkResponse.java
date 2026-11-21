package com.amp.whatnext.expert.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.time.LocalDateTime;
import java.util.List;

public record ExpertWorkResponse(
        String jobId, String skillId, String title, String equipment, LocalDateTime createdAt,
        Analysis analysis, Skill skill
) {
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Analysis(String status, String stage, List<Progress> progress, String error) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Progress(String stage, String message) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Skill(@JsonProperty("skill_id") String skillId, String title, String status,
                        @JsonProperty("n_steps") Integer stepCount, boolean legacy) {
    }
}
