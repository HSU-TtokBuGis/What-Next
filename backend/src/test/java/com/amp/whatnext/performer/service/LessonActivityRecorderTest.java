package com.amp.whatnext.performer.service;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiResponse;
import com.amp.whatnext.performer.entity.HelpRequest;
import com.amp.whatnext.performer.entity.LessonSession;
import com.amp.whatnext.performer.event.HelpRequestCreatedEvent;
import com.amp.whatnext.performer.repository.HelpRequestRepository;
import com.amp.whatnext.performer.repository.LessonSessionRepository;
import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.entity.User;
import com.amp.whatnext.user.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.context.ApplicationEventPublisher;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class LessonActivityRecorderTest {
    private static final AuthUser PERFORMER = new AuthUser(7L, Role.PERFORMER, 1L);

    private final UserRepository userRepository = mock(UserRepository.class);
    private final LessonSessionRepository lessonSessionRepository = mock(LessonSessionRepository.class);
    private final HelpRequestRepository helpRequestRepository = mock(HelpRequestRepository.class);
    private final ApplicationEventPublisher eventPublisher = mock(ApplicationEventPublisher.class);
    private final User user = mock(User.class);

    private LessonActivityRecorder recorder;

    @BeforeEach
    void setUp() {
        when(userRepository.getReferenceById(PERFORMER.userId())).thenReturn(user);
        recorder = new LessonActivityRecorder(JsonMapper.builder().build(),
                userRepository, lessonSessionRepository, helpRequestRepository, eventPublisher);
    }

    @Test
    void 레슨을_시작하면_시작한_사용자와_함께_세션을_기록한다() {
        recorder.recordSessionStart(PERFORMER, ok("""
                {"session_id": "s5", "skill_id": "buds_auto", "step": {"step_id": "s01"}}"""));

        ArgumentCaptor<LessonSession> saved = ArgumentCaptor.forClass(LessonSession.class);
        verify(lessonSessionRepository).save(saved.capture());
        assertThat(saved.getValue().getAiSessionId()).isEqualTo("s5");
        assertThat(saved.getValue().getSkillId()).isEqualTo("buds_auto");
        assertThat(saved.getValue().getUser()).isSameAs(user);
    }

    @Test
    void 레슨_시작이_실패하면_기록하지_않는다() {
        recorder.recordSessionStart(PERFORMER, response(404, """
                {"error": "skill 없음: nope"}"""));

        verify(lessonSessionRepository, never()).save(any());
    }

    @Test
    void 전수자에게_전달된_질문은_보낸_도움_요청으로_기록한다() {
        when(helpRequestRepository.existsByUserIdAndAiRequestId(PERFORMER.userId(), "q-7d269bbd84")).thenReturn(false);

        recorder.recordEscalation(PERFORMER, ok("""
                {"status": "NEEDS_EXPERT", "request_id": "q-7d269bbd84", "skill_id": "buds_auto",
                 "step_id": "s02", "question": "보증기간은 얼마나 돼요?", "source": "escalated"}"""));

        ArgumentCaptor<HelpRequest> saved = ArgumentCaptor.forClass(HelpRequest.class);
        verify(helpRequestRepository).save(saved.capture());
        assertThat(saved.getValue().getAiRequestId()).isEqualTo("q-7d269bbd84");
        assertThat(saved.getValue().getStepId()).isEqualTo("s02");
        assertThat(saved.getValue().getQuestion()).isEqualTo("보증기간은 얼마나 돼요?");
        assertThat(saved.getValue().getUser()).isSameAs(user);
    }

    @Test
    void 처음_생긴_도움_요청이면_전수자_알림_이벤트를_발행한다() {
        when(helpRequestRepository.existsByAiRequestId("q-7d269bbd84")).thenReturn(false);

        recorder.recordEscalation(PERFORMER, ok("""
                {"status": "NEEDS_EXPERT", "request_id": "q-7d269bbd84", "skill_id": "buds_auto",
                 "question": "보증기간은 얼마나 돼요?"}"""));

        verify(eventPublisher).publishEvent(new HelpRequestCreatedEvent("q-7d269bbd84", "보증기간은 얼마나 돼요?", 1L));
    }

    @Test
    void 다른_수행자가_이미_보낸_요청에_묶이면_기록만_하고_다시_알리지_않는다() {
        when(helpRequestRepository.existsByAiRequestId("q-7d269bbd84")).thenReturn(true);

        recorder.recordEscalation(PERFORMER, ok("""
                {"status": "NEEDS_EXPERT", "request_id": "q-7d269bbd84", "skill_id": "buds_auto",
                 "question": "보증기간은 얼마나 돼요?"}"""));

        verify(helpRequestRepository).save(any());
        verify(eventPublisher, never()).publishEvent(any(Object.class));
    }

    @Test
    void AI가_답한_질문은_기록하지_않는다() {
        recorder.recordEscalation(PERFORMER, ok("""
                {"status": "ANSWERED", "skill_id": "buds_auto", "question": "이거 어떻게 해요?"}"""));

        verify(helpRequestRepository, never()).save(any());
    }

    @Test
    void 같은_요청에_묶인_질문은_다시_기록하지_않는다() {
        when(helpRequestRepository.existsByUserIdAndAiRequestId(PERFORMER.userId(), "q-7d269bbd84")).thenReturn(true);

        recorder.recordEscalation(PERFORMER, ok("""
                {"status": "NEEDS_EXPERT", "request_id": "q-7d269bbd84", "skill_id": "buds_auto"}"""));

        verify(helpRequestRepository, never()).save(any());
    }

    @Test
    void 읽을_수_없는_응답이면_기록하지_않는다() {
        recorder.recordEscalation(PERFORMER, ok("<html>tunnel error</html>"));

        verify(helpRequestRepository, never()).save(any());
    }

    private static AiResponse ok(String body) {
        return response(200, body);
    }

    private static AiResponse response(int status, String body) {
        return new AiResponse(status, "application/json", body.getBytes(StandardCharsets.UTF_8));
    }
}
