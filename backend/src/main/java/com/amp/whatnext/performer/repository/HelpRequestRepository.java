package com.amp.whatnext.performer.repository;

import com.amp.whatnext.performer.entity.HelpRequest;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

public interface HelpRequestRepository extends JpaRepository<HelpRequest, Long> {
    boolean existsByUserIdAndAiRequestId(Long userId, String aiRequestId);

    boolean existsByAiRequestId(String aiRequestId);

    List<HelpRequest> findAllByUserIdOrderByCreatedAtDesc(Long userId);

    Optional<HelpRequest> findByUserIdAndAiRequestId(Long userId, String aiRequestId);

    @Query("select distinct request.user.id from HelpRequest request where request.aiRequestId = :requestId")
    List<Long> findRequesterIds(@Param("requestId") String requestId);
}
