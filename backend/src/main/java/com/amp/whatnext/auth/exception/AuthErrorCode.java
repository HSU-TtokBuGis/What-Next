package com.amp.whatnext.auth.exception;

import com.amp.whatnext.global.response.code.BaseResponseCode;
import lombok.AllArgsConstructor;
import lombok.Getter;

import static com.amp.whatnext.global.constant.StaticValue.NOT_FOUND;

@Getter
@AllArgsConstructor
public enum AuthErrorCode implements BaseResponseCode {
    INVALID_ORG_CODE("INVALID_ORG_CODE", NOT_FOUND, "존재하지 않는 조직 코드예요.");

    private final String code;
    private final int httpStatus;
    private final String message;
}
