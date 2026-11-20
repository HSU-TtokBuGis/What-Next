package com.amp.whatnext.auth.dto;

import jakarta.validation.constraints.NotBlank;

import java.util.Locale;

public record OrganizationVerifyRequest(
        @NotBlank(message = "조직 코드를 입력해 주세요.") String code
) {
    public String normalizedCode() {
        return code.trim().toUpperCase(Locale.ROOT);
    }
}
