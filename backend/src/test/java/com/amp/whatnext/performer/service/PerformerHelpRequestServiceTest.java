package com.amp.whatnext.performer.service;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import com.amp.whatnext.performer.dto.HelpRequestResponse;
import com.amp.whatnext.performer.entity.HelpRequest;
import com.amp.whatnext.performer.exception.PerformerErrorCode;
import com.amp.whatnext.performer.repository.HelpRequestRepository;
import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.entity.User;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class PerformerHelpRequestServiceTest {
    private static final AuthUser PERFORMER = new AuthUser(7L, Role.PERFORMER, 1L);
    private static final String ALL_REQUESTS = "/api/expert/requests/all";

    private final HelpRequestRepository helpRequestRepository = mock(HelpRequestRepository.class);
    private final AiClient aiClient = mock(AiClient.class);
    private final PerformerHelpRequestService service =
            new PerformerHelpRequestService(helpRequestRepository, aiClient, JsonMapper.builder().build());

    @Test
    void 보낸_요청이_없으면_AI_서버를_부르지_않고_빈_목록을_준다() {
        when(helpRequestRepository.findAllByUserIdOrderByCreatedAtDesc(PERFORMER.userId())).thenReturn(List.of());

        assertThat(service.getMyHelpRequests(PERFORMER)).isEmpty();
        verify(aiClient, never()).get(anyString());
    }

    @Test
    void 내가_보낸_요청만_AI_서버의_최신_상태로_보여준다() {
        when(helpRequestRepository.findAllByUserIdOrderByCreatedAtDesc(PERFORMER.userId()))
                .thenReturn(List.of(record("q-new"), record("q-old")));
        when(aiClient.get(ALL_REQUESTS)).thenReturn(ok("""
                [
                 {"request_id": "q-old", "skill_id": "buds_auto", "step_id": "s01", "question": "좌우 구분은?",
                  "status": "answered", "created_at": 1795009046.2, "answer": "L·R 표시가 있어요.", "answered_at": 1795009050.0},
                 {"request_id": "q-other", "skill_id": "buds_auto", "step_id": "s01", "question": "남의 질문",
                  "status": "open", "created_at": 1795009047.0, "answer": null, "answered_at": null},
                 {"request_id": "q-new", "skill_id": "buds_auto", "step_id": "s02", "question": "보증기간은?",
                  "status": "open", "created_at": 1795009048.0, "answer": null, "answered_at": null, "asked_count": 2}
                ]"""));

        List<HelpRequestResponse> result = service.getMyHelpRequests(PERFORMER);

        assertThat(result).extracting(HelpRequestResponse::requestId).containsExactly("q-new", "q-old");
        assertThat(result.get(1).status()).isEqualTo("answered");
        assertThat(result.get(1).answer()).isEqualTo("L·R 표시가 있어요.");
    }

    @Test
    void AI_서버에서_사라진_요청은_내_기록으로_미답변_상태를_보여준다() {
        HelpRequest lost = mock(HelpRequest.class);
        when(lost.getAiRequestId()).thenReturn("q-lost");
        when(lost.getSkillId()).thenReturn("buds_auto");
        when(lost.getStepId()).thenReturn("s03");
        when(lost.getQuestion()).thenReturn("배터리는요?");
        when(lost.getCreatedAt()).thenReturn(LocalDateTime.of(2026, 11, 21, 10, 0));
        when(helpRequestRepository.findAllByUserIdOrderByCreatedAtDesc(PERFORMER.userId())).thenReturn(List.of(lost));
        when(aiClient.get(ALL_REQUESTS)).thenReturn(ok("[]"));

        HelpRequestResponse result = service.getMyHelpRequests(PERFORMER).getFirst();

        assertThat(result.requestId()).isEqualTo("q-lost");
        assertThat(result.status()).isEqualTo("open");
        assertThat(result.question()).isEqualTo("배터리는요?");
        assertThat(result.answer()).isNull();
    }

    @Test
    void 내가_보내지_않은_요청의_상세는_찾을_수_없다() {
        when(helpRequestRepository.findByUserIdAndAiRequestId(PERFORMER.userId(), "q-other")).thenReturn(Optional.empty());

        assertThatThrownBy(() -> service.getMyHelpRequest(PERFORMER, "q-other"))
                .isInstanceOf(BaseException.class)
                .extracting(exception -> ((BaseException) exception).getBaseResponseCode())
                .isEqualTo(PerformerErrorCode.HELP_REQUEST_NOT_FOUND);
        verify(aiClient, never()).get(anyString());
    }

    @Test
    void AI_서버가_오류를_주면_AI_연결_실패로_알린다() {
        when(helpRequestRepository.findAllByUserIdOrderByCreatedAtDesc(PERFORMER.userId())).thenReturn(List.of(record("q-1")));
        when(aiClient.get(ALL_REQUESTS)).thenReturn(new AiResponse(401, "application/json",
                "{\"code\": \"ACCESS_KEY\"}".getBytes(StandardCharsets.UTF_8)));

        assertThatThrownBy(() -> service.getMyHelpRequests(PERFORMER))
                .isInstanceOf(BaseException.class)
                .extracting(exception -> ((BaseException) exception).getBaseResponseCode())
                .isEqualTo(ErrorResponseCode.AI_UNAVAILABLE);
    }

    private static HelpRequest record(String requestId) {
        return HelpRequest.create(requestId, "buds_auto", "s01", "질문", mock(User.class));
    }

    private static AiResponse ok(String body) {
        return new AiResponse(200, "application/json", body.getBytes(StandardCharsets.UTF_8));
    }
}
