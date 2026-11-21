package com.amp.whatnext.expert.service;

import com.amp.whatnext.expert.dto.ExpertWorkResponse;
import com.amp.whatnext.expert.dto.ExpertWorkResponse.Analysis;
import com.amp.whatnext.expert.dto.ExpertWorkResponse.Skill;
import com.amp.whatnext.expert.entity.ExpertWork;
import com.amp.whatnext.expert.repository.ExpertWorkRepository;
import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Service;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Service
@RequiredArgsConstructor
public class ExpertWorkService {
    private final ExpertWorkRepository expertWorkRepository;
    private final ExpertSkillService expertSkillService;
    private final ObjectMapper objectMapper;

    public List<ExpertWorkResponse> getMyWorks(Long userId) {
        List<ExpertWork> works = expertWorkRepository.findAllByUserIdOrderByCreatedAtDescIdDesc(userId);
        if (works.isEmpty()) {
            return List.of();
        }

        Map<String, Skill> skills = new HashMap<>();
        for (Skill skill : read(expertSkillService.getSkills(), Skill[].class)) {
            skills.put(skill.skillId(), skill);
        }

        Set<String> seenSkills = new HashSet<>();
        List<ExpertWorkResponse> result = new ArrayList<>();
        for (ExpertWork work : works) {
            if (!seenSkills.add(work.getSkillId())) {
                continue;
            }
            Skill skill = skills.get(work.getSkillId());
            if (skill != null && skill.legacy()) {
                continue;
            }
            AiResponse job = expertSkillService.getJob(work.getJobId());
            Analysis analysis = job.statusCode() == 404 ? null : read(job, Analysis.class);
            result.add(new ExpertWorkResponse(work.getJobId(), work.getSkillId(),
                    skill == null ? work.getTitle() : skill.title(), work.getEquipment(),
                    work.getCreatedAt(), analysis, skill));
        }
        return result;
    }

    private <T> T read(AiResponse response, Class<T> type) {
        if (!HttpStatusCode.valueOf(response.statusCode()).is2xxSuccessful()) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
        try {
            T result = objectMapper.readValue(response.body(), type);
            if (result != null) {
                return result;
            }
        } catch (JacksonException exception) {
            throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
        }
        throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
    }
}
