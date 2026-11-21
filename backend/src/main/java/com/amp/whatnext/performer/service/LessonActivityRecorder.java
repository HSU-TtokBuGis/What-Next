package com.amp.whatnext.performer.service;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiResponse;
import com.amp.whatnext.performer.dto.AiQaAnswer;
import com.amp.whatnext.performer.dto.AiSessionView;
import com.amp.whatnext.performer.entity.HelpRequest;
import com.amp.whatnext.performer.entity.LessonSession;
import com.amp.whatnext.performer.event.HelpRequestCreatedEvent;
import com.amp.whatnext.performer.repository.HelpRequestRepository;
import com.amp.whatnext.performer.repository.LessonSessionRepository;
import com.amp.whatnext.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

import java.util.Optional;

@Slf4j
@Component
@RequiredArgsConstructor
public class LessonActivityRecorder {
    private static final int OK = 200;

    private final ObjectMapper objectMapper;
    private final UserRepository userRepository;
    private final LessonSessionRepository lessonSessionRepository;
    private final HelpRequestRepository helpRequestRepository;
    private final ApplicationEventPublisher eventPublisher;

    @Transactional
    public void recordSessionStart(AuthUser authUser, AiResponse response) {
        read(response, AiSessionView.class).ifPresent(view -> lessonSessionRepository.save(
                LessonSession.start(view.sessionId(), view.skillId(), userRepository.getReferenceById(authUser.userId()))));
    }

    @Transactional
    public void recordEscalation(AuthUser authUser, AiResponse response) {
        read(response, AiQaAnswer.class)
                .filter(AiQaAnswer::isEscalated)
                .filter(answer -> !helpRequestRepository.existsByUserIdAndAiRequestId(authUser.userId(), answer.requestId()))
                .ifPresent(answer -> recordHelpRequest(authUser, answer));
    }

    private void recordHelpRequest(AuthUser authUser, AiQaAnswer answer) {
        boolean newRequest = !helpRequestRepository.existsByAiRequestId(answer.requestId());
        helpRequestRepository.save(HelpRequest.create(
                answer.requestId(), answer.skillId(), answer.stepId(), answer.question(),
                userRepository.getReferenceById(authUser.userId())));
        if (newRequest) {
            eventPublisher.publishEvent(
                    new HelpRequestCreatedEvent(answer.requestId(), answer.question(), authUser.organizationId()));
        }
    }

    private <T> Optional<T> read(AiResponse response, Class<T> type) {
        if (response.statusCode() != OK) {
            return Optional.empty();
        }
        try {
            return Optional.of(objectMapper.readValue(response.body(), type));
        } catch (JacksonException exception) {
            log.warn("AI 응답을 기록용으로 읽지 못했습니다: {}", exception.getOriginalMessage());
            return Optional.empty();
        }
    }
}
