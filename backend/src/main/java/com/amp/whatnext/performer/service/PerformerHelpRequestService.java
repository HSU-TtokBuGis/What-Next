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
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class PerformerHelpRequestService {
    private static final int OK = 200;

    private final HelpRequestRepository helpRequestRepository;
    private final AiClient aiClient;
    private final ObjectMapper objectMapper;

    public List<HelpRequestResponse> getMyHelpRequests(AuthUser authUser) {
        List<HelpRequest> records = helpRequestRepository.findAllByUserIdOrderByCreatedAtDesc(authUser.userId());
        if (records.isEmpty()) {
            return List.of();
        }
        Map<String, HelpRequestResponse> latest = fetchLatestFromAi();
        return records.stream()
                .map(record -> merge(record, latest))
                .toList();
    }

    public HelpRequestResponse getMyHelpRequest(AuthUser authUser, String requestId) {
        HelpRequest record = helpRequestRepository.findByUserIdAndAiRequestId(authUser.userId(), requestId)
                .orElseThrow(() -> new BaseException(PerformerErrorCode.HELP_REQUEST_NOT_FOUND));
        return merge(record, fetchLatestFromAi());
    }

    private HelpRequestResponse merge(HelpRequest record, Map<String, HelpRequestResponse> latest) {
        HelpRequestResponse fromAi = latest.get(record.getAiRequestId());
        return fromAi != null ? fromAi : HelpRequestResponse.unansweredFrom(record);
    }

    private Map<String, HelpRequestResponse> fetchLatestFromAi() {
        AiResponse response = aiClient.get("/api/expert/requests/all");
        if (response.statusCode() != OK) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
        try {
            return Arrays.stream(objectMapper.readValue(response.body(), HelpRequestResponse[].class))
                    .collect(Collectors.toMap(HelpRequestResponse::requestId, Function.identity(), (first, second) -> first));
        } catch (JacksonException exception) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
    }
}
