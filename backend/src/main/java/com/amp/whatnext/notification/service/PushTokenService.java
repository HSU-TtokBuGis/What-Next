package com.amp.whatnext.notification.service;

import com.amp.whatnext.notification.entity.PushToken;
import com.amp.whatnext.notification.repository.PushTokenRepository;
import com.amp.whatnext.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
public class PushTokenService {
    private final PushTokenRepository pushTokenRepository;
    private final UserRepository userRepository;

    @Transactional
    public void register(Long userId, String token) {
        pushTokenRepository.save(new PushToken(token.strip(), userRepository.getReferenceById(userId)));
    }
}
