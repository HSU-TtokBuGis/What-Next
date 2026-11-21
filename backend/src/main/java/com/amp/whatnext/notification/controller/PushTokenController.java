package com.amp.whatnext.notification.controller;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.notification.dto.PushTokenRequest;
import com.amp.whatnext.notification.service.PushTokenService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
public class PushTokenController {
    private final PushTokenService pushTokenService;

    @PutMapping("/api/notifications/push-token")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void register(@AuthenticationPrincipal AuthUser authUser, @Valid @RequestBody PushTokenRequest request) {
        pushTokenService.register(authUser.userId(), request.token());
    }
}
