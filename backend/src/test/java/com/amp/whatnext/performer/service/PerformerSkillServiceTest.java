package com.amp.whatnext.performer.service;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import com.amp.whatnext.user.entity.Role;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class PerformerSkillServiceTest {
    private static final AuthUser OTHER_PERFORMER = new AuthUser(9L, Role.PERFORMER, 2L);
    private static final byte[] FRAME = "{\"image_base64\": \"x\"}".getBytes(StandardCharsets.UTF_8);

    private final JsonMapper jsonMapper = JsonMapper.builder().build();
    private final AiClient aiClient = mock(AiClient.class);
    private final SkillAccessPolicy skillAccessPolicy = mock(SkillAccessPolicy.class);
    private final PerformerSkillService service = new PerformerSkillService(aiClient, skillAccessPolicy, jsonMapper);

    @Test
    void 목록에서_다른_조직이_등록한_Skill을_뺀다() {
        when(aiClient.get("/api/skills")).thenReturn(ok("""
                [{"skill_id": "buds_auto"}, {"skill_id": "hsu_skill"}]"""));
        when(skillAccessPolicy.hiddenSkillIds(OTHER_PERFORMER)).thenReturn(Set.of("hsu_skill"));

        JsonNode skills = read(service.getSkills(OTHER_PERFORMER));

        assertThat(skills).hasSize(1);
        assertThat(skills.get(0).path("skill_id").asString()).isEqualTo("buds_auto");
    }

    @Test
    void 숨길_Skill이_없으면_AI_응답을_그대로_돌려준다() {
        AiResponse response = ok("[{\"skill_id\": \"buds_auto\"}]");
        when(aiClient.get("/api/skills")).thenReturn(response);
        when(skillAccessPolicy.hiddenSkillIds(OTHER_PERFORMER)).thenReturn(Set.of());

        assertThat(service.getSkills(OTHER_PERFORMER)).isSameAs(response);
    }

    @Test
    void 다른_조직_Skill의_상세와_단계는_AI에_묻지_않고_거부한다() {
        doThrow(BaseException.class).when(skillAccessPolicy).requireAccessible(OTHER_PERFORMER, "hsu_skill");

        assertThatThrownBy(() -> service.getSkill(OTHER_PERFORMER, "hsu_skill")).isInstanceOf(BaseException.class);
        assertThatThrownBy(() -> service.getStep(OTHER_PERFORMER, "hsu_skill", "s01")).isInstanceOf(BaseException.class);
        verify(aiClient, never()).get(anyString(), any(Object[].class));
    }

    @Test
    void 인식된_Skill이_다른_조직_것이면_인식하지_못한_것으로_바꾼다() {
        when(aiClient.postJson("/api/recognize", FRAME)).thenReturn(ok("""
                {"recognized": true, "ambiguous": false, "skill_id": "hsu_skill", "title": "HSU 작업",
                 "candidates": [{"skill_id": "hsu_skill"}, {"skill_id": "buds_auto"}]}"""));
        when(skillAccessPolicy.hiddenSkillIds(OTHER_PERFORMER)).thenReturn(Set.of("hsu_skill"));

        JsonNode result = read(service.recognize(OTHER_PERFORMER, FRAME));

        assertThat(result.path("recognized").asBoolean()).isFalse();
        assertThat(result.path("skill_id").isNull()).isTrue();
        assertThat(result.path("title").isNull()).isTrue();
        assertThat(result.path("candidates")).hasSize(1);
        assertThat(result.path("candidates").get(0).path("skill_id").asString()).isEqualTo("buds_auto");
    }

    @Test
    void AI_오류_응답은_조직_검사_없이_그대로_돌려준다() {
        AiResponse error = new AiResponse(503, "application/json", "{\"error\": \"down\"}".getBytes(StandardCharsets.UTF_8));
        when(aiClient.get("/api/skills")).thenReturn(error);

        assertThat(service.getSkills(OTHER_PERFORMER)).isSameAs(error);
        verify(skillAccessPolicy, never()).hiddenSkillIds(any());
    }

    private JsonNode read(AiResponse response) {
        return jsonMapper.readTree(response.body());
    }

    private static AiResponse ok(String body) {
        return new AiResponse(200, "application/json", body.getBytes(StandardCharsets.UTF_8));
    }
}
