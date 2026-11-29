package com.amp.whatnext.performer.service;

import com.amp.whatnext.expert.repository.ExpertWorkRepository;
import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import com.amp.whatnext.global.security.AuthUser;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.HashSet;
import java.util.Set;

@Component
@RequiredArgsConstructor
public class SkillAccessPolicy {
    private final ExpertWorkRepository expertWorkRepository;

    public void requireAccessible(AuthUser authUser, String skillId) {
        if (skillId != null && expertWorkRepository.existsBySkillId(skillId)
                && !expertWorkRepository.existsBySkillIdAndOrganizationId(skillId, authUser.organizationId())) {
            throw new BaseException(ErrorResponseCode.ACCESS_DENIED_REQUEST);
        }
    }

    public Set<String> hiddenSkillIds(AuthUser authUser) {
        Set<String> hidden = new HashSet<>(
                expertWorkRepository.findSkillIdsRegisteredByOtherOrganizations(authUser.organizationId()));
        hidden.removeAll(expertWorkRepository.findSkillIdsByOrganizationId(authUser.organizationId()));
        return hidden;
    }
}
