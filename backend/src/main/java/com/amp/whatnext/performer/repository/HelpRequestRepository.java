package com.amp.whatnext.performer.repository;

import com.amp.whatnext.performer.entity.HelpRequest;
import org.springframework.data.jpa.repository.JpaRepository;

public interface HelpRequestRepository extends JpaRepository<HelpRequest, Long> {
    boolean existsByUserIdAndAiRequestId(Long userId, String aiRequestId);
}
