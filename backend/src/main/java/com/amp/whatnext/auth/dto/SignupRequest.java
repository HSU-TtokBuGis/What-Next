package com.amp.whatnext.auth.dto;

import com.amp.whatnext.user.entity.Role;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.util.Locale;

public record SignupRequest(
        @NotBlank(message = "이름을 입력해 주세요.") @Size(max = 30, message = "이름은 30자 이하로 입력해 주세요.") String name,
        @NotBlank(message = "이메일을 입력해 주세요.") @Email(message = "이메일 형식이 올바르지 않아요.") String email,
        @NotBlank(message = "비밀번호를 입력해 주세요.") @Size(min = 8, message = "비밀번호는 8자 이상이어야 해요.") String password,
        @NotNull(message = "역할을 선택해 주세요.") Role role,
        @NotNull(message = "소속 조직을 선택해 주세요.") Long organizationId
) {
    public String normalizedEmail() {
        return email.trim().toLowerCase(Locale.ROOT);
    }

    public String trimmedName() {
        return name.trim();
    }
}
