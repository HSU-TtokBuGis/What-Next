package com.amp.whatnext.performer.service;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Service;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.Set;

@Service
@RequiredArgsConstructor
public class PerformerSkillService {
    private static final String SKILL_ID = "skill_id";
    private static final String CANDIDATES = "candidates";

    private final AiClient aiClient;
    private final SkillAccessPolicy skillAccessPolicy;
    private final ObjectMapper objectMapper;

    public AiResponse getSkills(AuthUser authUser) {
        AiResponse response = aiClient.get("/api/skills");
        Set<String> hidden = hiddenSkillIdsFor(authUser, response);
        if (hidden.isEmpty()) {
            return response;
        }
        JsonNode skills = read(response);
        if (!skills.isArray()) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
        return withBody(response, withoutHidden(skills, hidden));
    }

    public AiResponse getSkill(AuthUser authUser, String skillId) {
        skillAccessPolicy.requireAccessible(authUser, skillId);
        return aiClient.get("/api/skills/{skillId}", skillId);
    }

    public AiResponse getStep(AuthUser authUser, String skillId, String stepId) {
        skillAccessPolicy.requireAccessible(authUser, skillId);
        return aiClient.get("/api/skills/{skillId}/steps/{stepId}", skillId, stepId);
    }

    public AiResponse recognize(AuthUser authUser, byte[] frame) {
        AiResponse response = aiClient.postJson("/api/recognize", frame);
        Set<String> hidden = hiddenSkillIdsFor(authUser, response);
        if (hidden.isEmpty()) {
            return response;
        }
        if (!(read(response) instanceof ObjectNode result)) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
        if (hidden.contains(result.path(SKILL_ID).asString(""))) {
            result.put("recognized", false);
            result.putNull(SKILL_ID);
            result.putNull("title");
        }
        if (result.path(CANDIDATES).isArray()) {
            ArrayNode candidates = withoutHidden(result.path(CANDIDATES), hidden);
            result.set(CANDIDATES, candidates);
            if (candidates.size() < 2) {
                result.put("ambiguous", false);
            }
        }
        return withBody(response, result);
    }

    private Set<String> hiddenSkillIdsFor(AuthUser authUser, AiResponse response) {
        if (!HttpStatusCode.valueOf(response.statusCode()).is2xxSuccessful()) {
            return Set.of();
        }
        return skillAccessPolicy.hiddenSkillIds(authUser);
    }

    private ArrayNode withoutHidden(JsonNode skills, Set<String> hidden) {
        ArrayNode visible = objectMapper.createArrayNode();
        for (JsonNode skill : skills) {
            if (!hidden.contains(skill.path(SKILL_ID).asString(""))) {
                visible.add(skill);
            }
        }
        return visible;
    }

    private JsonNode read(AiResponse response) {
        try {
            return objectMapper.readTree(response.body());
        } catch (JacksonException exception) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
    }

    private AiResponse withBody(AiResponse response, JsonNode body) {
        return new AiResponse(response.statusCode(), response.contentType(), objectMapper.writeValueAsBytes(body));
    }
}
