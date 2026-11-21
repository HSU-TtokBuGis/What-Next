package com.amp.whatnext.performer.exception;

import com.amp.whatnext.global.response.code.BaseResponseCode;
import lombok.AllArgsConstructor;
import lombok.Getter;

import static com.amp.whatnext.global.constant.StaticValue.NOT_FOUND;

@Getter
@AllArgsConstructor
public enum PerformerErrorCode implements BaseResponseCode {
    HELP_REQUEST_NOT_FOUND("HELP_REQUEST_NOT_FOUND", NOT_FOUND, "도움 요청을 찾을 수 없어요.");

    private final String code;
    private final int httpStatus;
    private final String message;
}
