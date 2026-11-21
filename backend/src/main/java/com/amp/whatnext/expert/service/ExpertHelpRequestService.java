package com.amp.whatnext.expert.service;

import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import com.amp.whatnext.notification.service.ExpoPushService;
import com.amp.whatnext.performer.repository.HelpRequestRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Service;

import java.util.Map;

@Slf4j
@Service
@RequiredArgsConstructor
public class ExpertHelpRequestService {
    private final AiClient aiClient;
    private final HelpRequestRepository helpRequestRepository;
    private final ExpoPushService expoPushService;

    public AiResponse getOpenRequests() {
        return aiClient.get("/api/expert/requests");
    }

    public AiResponse getAllRequests() {
        return aiClient.get("/api/expert/requests/all");
    }

    public AiResponse answerRequest(String requestId, byte[] body) {
        AiResponse response = aiClient.postJson("/api/expert/requests/{rid}/answer", body, requestId);
        if (HttpStatusCode.valueOf(response.statusCode()).is2xxSuccessful()) {
            notifyRequesters(requestId);
        }
        return response;
    }

    private void notifyRequesters(String requestId) {
        try {
            for (Long userId : helpRequestRepository.findRequesterIds(requestId)) {
                expoPushService.sendToUser(userId, "도움 요청에 답변이 도착했어요",
                        "보낸 도움 요청에서 답변을 확인해 주세요.", Map.of("requestId", requestId));
            }
        } catch (RuntimeException exception) {
            log.warn("Could not notify help request recipients ({})", exception.getClass().getSimpleName());
        }
    }
}
