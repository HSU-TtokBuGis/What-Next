package com.amp.whatnext.expert.service;

import com.amp.whatnext.expert.repository.ExpertWorkRepository;
import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ArrayNode;

import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.HashSet;
import java.util.Set;

@Service
@RequiredArgsConstructor
public class ExpertSkillService {
    private static final byte[] EMPTY_JSON = "{}".getBytes(StandardCharsets.UTF_8);

    private final AiClient aiClient;
    private final ExpertWorkRecorder expertWorkRecorder;
    private final ExpertWorkRepository expertWorkRepository;
    private final ObjectMapper objectMapper;

    AiResponse getSkills() {
        return aiClient.get("/api/expert/skills");
    }

    public AiResponse getSkills(AuthUser authUser) {
        AiResponse response = getSkills();
        if (!HttpStatusCode.valueOf(response.statusCode()).is2xxSuccessful()) {
            return response;
        }

        Set<String> skillIds = new HashSet<>(expertWorkRepository.findSkillIdsByOrganizationId(authUser.organizationId()));
        try {
            JsonNode skills = objectMapper.readTree(response.body());
            if (skills == null || !skills.isArray()) {
                throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
            }
            ArrayNode visibleSkills = objectMapper.createArrayNode();
            for (JsonNode skill : skills) {
                if (skillIds.contains(skill.path("skill_id").asString(""))) {
                    visibleSkills.add(skill);
                }
            }
            return new AiResponse(response.statusCode(), response.contentType(), objectMapper.writeValueAsBytes(visibleSkills));
        } catch (JacksonException exception) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
    }

    AiResponse getJob(String jobId) {
        return aiClient.get("/api/expert/jobs/{jobId}", jobId);
    }

    public AiResponse getJob(AuthUser authUser, String jobId) {
        if (!expertWorkRepository.existsByJobIdAndOrganizationId(jobId, authUser.organizationId())) {
            throw new BaseException(ErrorResponseCode.ACCESS_DENIED_REQUEST);
        }
        return getJob(jobId);
    }

    public AiResponse retryJob(AuthUser authUser, String jobId) {
        if (!expertWorkRepository.existsByJobIdAndOrganizationId(jobId, authUser.organizationId())
                || !expertWorkRepository.existsByUserIdAndJobId(authUser.userId(), jobId)) {
            throw new BaseException(ErrorResponseCode.ACCESS_DENIED_REQUEST);
        }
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

    public AiResponse getReview(AuthUser authUser, String skillId) {
        requireSkillInOrganization(authUser, skillId);
        return aiClient.get("/api/expert/skills/{id}/review", skillId);
    }

    public AiResponse editDraft(AuthUser authUser, String skillId, byte[] body) {
        requireSkillInOrganization(authUser, skillId);
        return aiClient.postJson("/api/expert/skills/{id}/edits", body, skillId);
    }

    public AiResponse approveDraft(AuthUser authUser, String skillId, byte[] body) {
        requireSkillInOrganization(authUser, skillId);
        return aiClient.postJson(AiClient.Timeout.APPROVAL, "/api/expert/skills/{id}/approve", body, skillId);
    }

    private void requireSkillInOrganization(AuthUser authUser, String skillId) {
        if (!expertWorkRepository.existsBySkillIdAndOrganizationId(skillId, authUser.organizationId())) {
            throw new BaseException(ErrorResponseCode.ACCESS_DENIED_REQUEST);
        }
    }
}
