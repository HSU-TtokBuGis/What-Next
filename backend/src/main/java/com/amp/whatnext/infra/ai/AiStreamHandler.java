package com.amp.whatnext.infra.ai;

import org.springframework.http.HttpHeaders;

import java.io.IOException;
import java.io.InputStream;

@FunctionalInterface
public interface AiStreamHandler {
    void handle(int statusCode, HttpHeaders headers, InputStream body) throws IOException;
}
