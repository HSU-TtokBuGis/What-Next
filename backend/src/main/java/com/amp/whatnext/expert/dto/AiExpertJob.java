package com.amp.whatnext.expert.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

@JsonIgnoreProperties(ignoreUnknown = true)
public record AiExpertJob(@JsonProperty("job_id") String jobId, Payload payload) {
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Payload(@JsonProperty("skill_id") String skillId, String title, String equipment) {
    }
}
