package com.amp.whatnext.expert.service;

import com.amp.whatnext.expert.dto.AiExpertJob;
import com.amp.whatnext.expert.entity.ExpertWork;
import com.amp.whatnext.expert.repository.ExpertWorkRepository;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiResponse;
import com.amp.whatnext.organization.repository.OrganizationRepository;
import com.amp.whatnext.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

@Slf4j
@Component
@RequiredArgsConstructor
public class ExpertWorkRecorder {
    private final ObjectMapper objectMapper;
    private final ExpertWorkRepository expertWorkRepository;
    private final UserRepository userRepository;
    private final OrganizationRepository organizationRepository;

    @Transactional
    public void recordUpload(AuthUser authUser, AiResponse response) {
        if (!HttpStatusCode.valueOf(response.statusCode()).is2xxSuccessful()) {
            return;
        }

        AiExpertJob job;
        try {
            job = objectMapper.readValue(response.body(), AiExpertJob.class);
        } catch (JacksonException exception) {
            log.warn("AI 업로드 응답을 읽지 못해 작업을 기록하지 못했습니다: {}", exception.getOriginalMessage());
            return;
        }

        if (job == null || job.jobId() == null || job.jobId().isBlank()
                || job.payload() == null || job.payload().skillId() == null || job.payload().skillId().isBlank()) {
            log.warn("AI 업로드 응답에 작업 ID 또는 스킬 ID가 없어 작업을 기록하지 못했습니다.");
            return;
        }

        AiExpertJob.Payload payload = job.payload();
        expertWorkRepository.save(ExpertWork.create(
                job.jobId(), payload.skillId(), payload.title(), payload.equipment(),
                userRepository.getReferenceById(authUser.userId()),
                organizationRepository.getReferenceById(authUser.organizationId())
        ));
    }

    @Transactional
    public void recordRetry(AuthUser authUser, String previousJobId, AiResponse response) {
        if (HttpStatusCode.valueOf(response.statusCode()).is2xxSuccessful()
                && expertWorkRepository.existsByUserIdAndJobId(authUser.userId(), previousJobId)) {
            recordUpload(authUser, response);
        }
    }
}
