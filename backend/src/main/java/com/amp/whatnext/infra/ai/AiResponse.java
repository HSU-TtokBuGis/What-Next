package com.amp.whatnext.infra.ai;

public record AiResponse(int statusCode, String contentType, byte[] body) {
}
