package com.amp.whatnext.performer.event;

import com.amp.whatnext.notification.service.ExpoPushService;
import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import java.util.Map;

@Slf4j
@Component
@RequiredArgsConstructor
public class HelpRequestCreatedListener {
    private static final String TITLE = "새 도움 요청이 도착했어요";
    private static final String FALLBACK_BODY = "받은 도움 요청에서 질문을 확인해 주세요.";
    private static final int PREVIEW_LENGTH = 80;

    private final UserRepository userRepository;
    private final ExpoPushService expoPushService;

    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
    public void notifyExperts(HelpRequestCreatedEvent event) {
        try {
            Map<String, String> data = Map.of("requestId", event.aiRequestId());
            String body = preview(event.question());
            for (Long expertId : userRepository.findIdsByOrganizationIdAndRole(event.organizationId(), Role.EXPERT)) {
                expoPushService.sendToUser(expertId, TITLE, body, data);
            }
        } catch (RuntimeException exception) {
            log.warn("Could not notify experts of help request {} ({})",
                    event.aiRequestId(), exception.getClass().getSimpleName());
        }
    }

    private String preview(String question) {
        if (question == null || question.isBlank()) {
            return FALLBACK_BODY;
        }
        String trimmed = question.strip();
        return trimmed.length() <= PREVIEW_LENGTH ? trimmed : trimmed.substring(0, PREVIEW_LENGTH) + "…";
    }
}
