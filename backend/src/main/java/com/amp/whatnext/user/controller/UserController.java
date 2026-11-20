package com.amp.whatnext.user.controller;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.user.dto.UserResponse;
import com.amp.whatnext.user.service.UserService;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
public class UserController {
    private final UserService userService;

    @GetMapping("/api/me")
    public UserResponse getMe(@AuthenticationPrincipal AuthUser authUser) {
        return userService.getMe(authUser);
    }
}
