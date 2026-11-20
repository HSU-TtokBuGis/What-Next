package com.amp.whatnext.auth.service;

import com.amp.whatnext.auth.dto.OrganizationVerifyRequest;
import com.amp.whatnext.auth.exception.AuthErrorCode;
import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.organization.dto.OrganizationResponse;
import com.amp.whatnext.organization.repository.OrganizationRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class AuthService {
    private final OrganizationRepository organizationRepository;

    public OrganizationResponse verifyOrganization(OrganizationVerifyRequest request) {
        return organizationRepository.findByCode(request.normalizedCode())
                .map(OrganizationResponse::from)
                .orElseThrow(() -> new BaseException(AuthErrorCode.INVALID_ORG_CODE));
    }
}
