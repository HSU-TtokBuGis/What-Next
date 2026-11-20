package com.amp.whatnext.infra.ai;

import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;

public record AiResponse(int statusCode, String contentType, byte[] body) {
    public ResponseEntity<byte[]> toResponseEntity() {
        ResponseEntity.BodyBuilder builder = ResponseEntity.status(statusCode);
        if (contentType != null) {
            builder.header(HttpHeaders.CONTENT_TYPE, contentType);
        }
        return builder.body(body);
    }
}
