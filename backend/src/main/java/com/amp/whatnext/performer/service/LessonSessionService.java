package com.amp.whatnext.performer.service;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

import java.nio.charset.StandardCharsets;

@Service
@RequiredArgsConstructor
public class LessonSessionService {
    private static final String SESSION_PATH = "/api/sessions/{sessionId}";
    private static final byte[] EMPTY_JSON = "{}".getBytes(StandardCharsets.UTF_8);

    private final AiClient aiClient;
    private final LessonActivityRecorder lessonActivityRecorder;
    private final SkillAccessPolicy skillAccessPolicy;
    private final ObjectMapper objectMapper;

    public AiResponse start(AuthUser authUser, byte[] body) {
        skillAccessPolicy.requireAccessible(authUser, requestedSkillId(body));
        AiResponse response = aiClient.postJson("/api/sessions", body);
        lessonActivityRecorder.recordSessionStart(authUser, response);
        return response;
    }

    public AiResponse getView(String sessionId) {
        return aiClient.get(SESSION_PATH, sessionId);
    }

    public AiResponse next(String sessionId) {
        return postToSession(sessionId, "next", null);
    }

    public AiResponse previous(String sessionId) {
        return postToSession(sessionId, "previous", null);
    }

    public AiResponse baseline(String sessionId, byte[] body) {
        return postToSession(sessionId, "baseline", body);
    }

    public AiResponse check(String sessionId, byte[] body) {
        return postToSession(sessionId, "check", body);
    }

    public AiResponse locate(String sessionId, byte[] body) {
        return postToSession(sessionId, "locate", body);
    }

    public AiResponse manualConfirm(String sessionId, byte[] body) {
        return postToSession(sessionId, "manual_confirm", body);
    }

    public AiResponse recordEvent(String sessionId, byte[] body) {
        return postToSession(sessionId, "events", body);
    }

    public AiResponse ask(AuthUser authUser, String sessionId, byte[] body) {
        AiResponse response = aiClient.postJson(
                AiClient.Timeout.QUESTION, SESSION_PATH + "/ask", body == null ? EMPTY_JSON : body, sessionId);
        lessonActivityRecorder.recordEscalation(authUser, response);
        return response;
    }

    public AiResponse escalate(AuthUser authUser, String sessionId, byte[] body) {
        AiResponse response = postToSession(sessionId, "escalate", body);
        lessonActivityRecorder.recordEscalation(authUser, response);
        return response;
    }

    public AiResponse getAnswers(String sessionId) {
        return aiClient.get(SESSION_PATH + "/answers", sessionId);
    }

    private String requestedSkillId(byte[] body) {
        try {
            JsonNode skillId = objectMapper.readTree(body).path("skill_id");
            return skillId.isString() ? skillId.asString() : null;
        } catch (JacksonException exception) {
            return null;
        }
    }

    private AiResponse postToSession(String sessionId, String action, byte[] body) {
        return aiClient.postJson(SESSION_PATH + "/" + action, body == null ? EMPTY_JSON : body, sessionId);
    }
}
