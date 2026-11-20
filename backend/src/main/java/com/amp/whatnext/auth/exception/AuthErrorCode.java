package com.amp.whatnext.auth.exception;

import com.amp.whatnext.global.response.code.BaseResponseCode;
import lombok.AllArgsConstructor;
import lombok.Getter;

import static com.amp.whatnext.global.constant.StaticValue.CONFLICT;
import static com.amp.whatnext.global.constant.StaticValue.FORBIDDEN;
import static com.amp.whatnext.global.constant.StaticValue.NOT_FOUND;
import static com.amp.whatnext.global.constant.StaticValue.UNAUTHORIZED;

@Getter
@AllArgsConstructor
public enum AuthErrorCode implements BaseResponseCode {
    INVALID_ORG_CODE("INVALID_ORG_CODE", NOT_FOUND, "존재하지 않는 조직 코드예요."),
    INVALID_CREDENTIALS("INVALID_CREDENTIALS", UNAUTHORIZED, "이메일 또는 비밀번호가 맞지 않아요."),
    ROLE_MISMATCH("ROLE_MISMATCH", FORBIDDEN, "선택한 역할과 계정의 역할이 달라요."),
    EMAIL_TAKEN("EMAIL_TAKEN", CONFLICT, "이미 가입된 이메일이에요.");

    private final String code;
    private final int httpStatus;
    private final String message;
}
