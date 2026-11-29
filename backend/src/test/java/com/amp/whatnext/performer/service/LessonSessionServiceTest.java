package com.amp.whatnext.performer.service;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import com.amp.whatnext.user.entity.Role;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class LessonSessionServiceTest {
    private static final AuthUser OTHER_PERFORMER = new AuthUser(9L, Role.PERFORMER, 2L);

    private final AiClient aiClient = mock(AiClient.class);
    private final LessonActivityRecorder recorder = mock(LessonActivityRecorder.class);
    private final SkillAccessPolicy skillAccessPolicy = mock(SkillAccessPolicy.class);
    private final LessonSessionService service =
            new LessonSessionService(aiClient, recorder, skillAccessPolicy, JsonMapper.builder().build());

    @Test
    void 다른_조직_Skill로는_레슨을_시작할_수_없다() {
        doThrow(BaseException.class).when(skillAccessPolicy).requireAccessible(OTHER_PERFORMER, "hsu_skill");

        assertThatThrownBy(() -> service.start(OTHER_PERFORMER, json("{\"skill_id\": \"hsu_skill\"}")))
                .isInstanceOf(BaseException.class);
        verify(aiClient, never()).postJson(anyString(), any(byte[].class), any(Object[].class));
    }

    @Test
    void 볼_수_있는_Skill이면_AI에_레슨_시작을_요청한다() {
        byte[] body = json("{\"skill_id\": \"buds_auto\"}");
        AiResponse started = new AiResponse(200, "application/json", json("{\"session_id\": \"s1\"}"));
        when(aiClient.postJson("/api/sessions", body)).thenReturn(started);

        assertThat(service.start(OTHER_PERFORMER, body)).isSameAs(started);
        verify(skillAccessPolicy).requireAccessible(OTHER_PERFORMER, "buds_auto");
        verify(recorder).recordSessionStart(OTHER_PERFORMER, started);
    }

    private static byte[] json(String value) {
        return value.getBytes(StandardCharsets.UTF_8);
    }
}
