package com.amp.whatnext.performer.repository;

import com.amp.whatnext.performer.entity.HelpRequest;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface HelpRequestRepository extends JpaRepository<HelpRequest, Long> {
    boolean existsByUserIdAndAiRequestId(Long userId, String aiRequestId);

    List<HelpRequest> findAllByUserIdOrderByCreatedAtDesc(Long userId);

    Optional<HelpRequest> findByUserIdAndAiRequestId(Long userId, String aiRequestId);
}
