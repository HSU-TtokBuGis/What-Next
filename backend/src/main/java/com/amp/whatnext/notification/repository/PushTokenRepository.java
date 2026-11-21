package com.amp.whatnext.notification.repository;

import com.amp.whatnext.notification.entity.PushToken;
import org.springframework.data.jpa.repository.JpaRepository;

public interface PushTokenRepository extends JpaRepository<PushToken, String> {
}
