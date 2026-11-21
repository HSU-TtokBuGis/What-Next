package com.amp.whatnext.expert.repository;

import com.amp.whatnext.expert.entity.ExpertWork;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ExpertWorkRepository extends JpaRepository<ExpertWork, Long> {
    boolean existsByUserIdAndJobId(Long userId, String jobId);

    List<ExpertWork> findAllByUserIdOrderByCreatedAtDescIdDesc(Long userId);
}
