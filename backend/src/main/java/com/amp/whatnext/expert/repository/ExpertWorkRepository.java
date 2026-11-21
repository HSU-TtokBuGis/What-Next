package com.amp.whatnext.expert.repository;

import com.amp.whatnext.expert.entity.ExpertWork;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

import java.util.List;

public interface ExpertWorkRepository extends JpaRepository<ExpertWork, Long> {
    boolean existsByUserIdAndJobId(Long userId, String jobId);

    boolean existsByJobIdAndOrganizationId(String jobId, Long organizationId);

    boolean existsBySkillIdAndOrganizationId(String skillId, Long organizationId);

    @Query("select distinct work.skillId from ExpertWork work where work.organization.id = :organizationId")
    List<String> findSkillIdsByOrganizationId(Long organizationId);

    List<ExpertWork> findAllByUserIdOrderByCreatedAtDescIdDesc(Long userId);
}
