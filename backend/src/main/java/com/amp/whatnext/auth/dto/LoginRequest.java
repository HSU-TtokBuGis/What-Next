package com.amp.whatnext.auth.dto;

import com.amp.whatnext.user.entity.Role;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.util.Locale;

public record LoginRequest(
        @NotBlank(message = "이메일을 입력해 주세요.") @Email(message = "이메일 형식이 올바르지 않아요.") String email,
        @NotBlank(message = "비밀번호를 입력해 주세요.") String password,
        @NotNull(message = "역할을 선택해 주세요.") Role role,
        @NotNull(message = "소속 조직을 선택해 주세요.") Long organizationId
) {
    public String normalizedEmail() {
        return email.trim().toLowerCase(Locale.ROOT);
    }
}
