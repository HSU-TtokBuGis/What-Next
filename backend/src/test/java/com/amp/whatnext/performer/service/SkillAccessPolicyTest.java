package com.amp.whatnext.performer.service;

import com.amp.whatnext.expert.repository.ExpertWorkRepository;
import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.user.entity.Role;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class SkillAccessPolicyTest {
    private static final AuthUser HSU_PERFORMER = new AuthUser(7L, Role.PERFORMER, 1L);

    private final ExpertWorkRepository expertWorkRepository = mock(ExpertWorkRepository.class);
    private final SkillAccessPolicy policy = new SkillAccessPolicy(expertWorkRepository);

    @Test
    void 다른_조직만_등록한_Skill은_거부한다() {
        when(expertWorkRepository.existsBySkillId("other_skill")).thenReturn(true);
        when(expertWorkRepository.existsBySkillIdAndOrganizationId("other_skill", 1L)).thenReturn(false);

        assertThatThrownBy(() -> policy.requireAccessible(HSU_PERFORMER, "other_skill"))
                .isInstanceOf(BaseException.class);
    }

    @Test
    void 우리_조직이_등록한_Skill은_허용한다() {
        when(expertWorkRepository.existsBySkillId("hsu_skill")).thenReturn(true);
        when(expertWorkRepository.existsBySkillIdAndOrganizationId("hsu_skill", 1L)).thenReturn(true);

        assertThatCode(() -> policy.requireAccessible(HSU_PERFORMER, "hsu_skill")).doesNotThrowAnyException();
    }

    @Test
    void 어느_조직도_등록하지_않은_시연용_Skill은_허용한다() {
        when(expertWorkRepository.existsBySkillId("buds_auto")).thenReturn(false);

        assertThatCode(() -> policy.requireAccessible(HSU_PERFORMER, "buds_auto")).doesNotThrowAnyException();
    }

    @Test
    void 다른_조직만_등록한_Skill을_숨길_목록으로_돌려준다() {
        when(expertWorkRepository.findSkillIdsRegisteredByOtherOrganizations(1L))
                .thenReturn(List.of("other_skill", "shared_skill"));
        when(expertWorkRepository.findSkillIdsByOrganizationId(1L)).thenReturn(List.of("shared_skill", "hsu_skill"));

        assertThat(policy.hiddenSkillIds(HSU_PERFORMER)).containsExactly("other_skill");
    }
}
