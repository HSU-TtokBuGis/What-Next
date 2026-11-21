package com.amp.whatnext.notification.repository;

import com.amp.whatnext.notification.entity.PushToken;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;

public interface PushTokenRepository extends JpaRepository<PushToken, String> {
    @Query("select p.token from PushToken p where p.user.id = :userId")
    List<String> findTokensByUserId(@Param("userId") Long userId);
}
