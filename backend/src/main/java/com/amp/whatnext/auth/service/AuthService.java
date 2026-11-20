package com.amp.whatnext.auth.service;

import com.amp.whatnext.auth.dto.AuthResponse;
import com.amp.whatnext.auth.dto.LoginRequest;
import com.amp.whatnext.auth.dto.OrganizationVerifyRequest;
import com.amp.whatnext.auth.dto.SignupRequest;
import com.amp.whatnext.auth.exception.AuthErrorCode;
import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.global.security.jwt.JwtProvider;
import com.amp.whatnext.organization.dto.OrganizationResponse;
import com.amp.whatnext.organization.entity.Organization;
import com.amp.whatnext.organization.repository.OrganizationRepository;
import com.amp.whatnext.user.dto.UserResponse;
import com.amp.whatnext.user.entity.User;
import com.amp.whatnext.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class AuthService {
    private final OrganizationRepository organizationRepository;
    private final UserRepository userRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtProvider jwtProvider;

    public OrganizationResponse verifyOrganization(OrganizationVerifyRequest request) {
        return organizationRepository.findByCode(request.normalizedCode())
                .map(OrganizationResponse::from)
                .orElseThrow(() -> new BaseException(AuthErrorCode.INVALID_ORG_CODE));
    }

    public AuthResponse login(LoginRequest request) {
        User user = userRepository.findByEmail(request.normalizedEmail())
                .filter(found -> passwordEncoder.matches(request.password(), found.getPassword()))
                .filter(found -> found.belongsTo(request.organizationId()))
                .orElseThrow(() -> new BaseException(AuthErrorCode.INVALID_CREDENTIALS));
        if (!user.hasRole(request.role())) {
            throw new BaseException(AuthErrorCode.ROLE_MISMATCH);
        }
        return issueToken(user);
    }

    @Transactional
    public AuthResponse signup(SignupRequest request) {
        Organization organization = organizationRepository.findById(request.organizationId())
                .orElseThrow(() -> new BaseException(AuthErrorCode.INVALID_ORG_CODE));
        String email = request.normalizedEmail();
        if (userRepository.existsByEmail(email)) {
            throw new BaseException(AuthErrorCode.EMAIL_TAKEN);
        }
        User user = userRepository.save(User.create(
                request.trimmedName(), email, passwordEncoder.encode(request.password()), request.role(), organization));
        return issueToken(user);
    }

    private AuthResponse issueToken(User user) {
        return new AuthResponse(jwtProvider.issue(AuthUser.from(user)), UserResponse.from(user));
    }
}
