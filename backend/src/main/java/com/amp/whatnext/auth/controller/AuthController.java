package com.amp.whatnext.auth.controller;

import com.amp.whatnext.auth.dto.AuthResponse;
import com.amp.whatnext.auth.dto.LoginRequest;
import com.amp.whatnext.auth.dto.OrganizationVerifyRequest;
import com.amp.whatnext.auth.dto.SignupRequest;
import com.amp.whatnext.auth.service.AuthService;
import com.amp.whatnext.organization.dto.OrganizationResponse;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/auth")
public class AuthController {
    private final AuthService authService;

    @PostMapping("/organizations/verify")
    public OrganizationResponse verifyOrganization(@Valid @RequestBody OrganizationVerifyRequest request) {
        return authService.verifyOrganization(request);
    }

    @PostMapping("/login")
    public AuthResponse login(@Valid @RequestBody LoginRequest request) {
        return authService.login(request);
    }

    @PostMapping("/signup")
    @ResponseStatus(HttpStatus.CREATED)
    public AuthResponse signup(@Valid @RequestBody SignupRequest request) {
        return authService.signup(request);
    }
}
