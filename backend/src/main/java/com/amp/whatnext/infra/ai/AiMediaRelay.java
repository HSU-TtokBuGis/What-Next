package com.amp.whatnext.infra.ai;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

import java.util.List;

@Component
@RequiredArgsConstructor
public class AiMediaRelay {
    private static final List<String> FORWARDED_REQUEST_HEADERS = List.of(
            HttpHeaders.RANGE, HttpHeaders.IF_RANGE, HttpHeaders.IF_NONE_MATCH, HttpHeaders.IF_MODIFIED_SINCE);
    private static final List<String> FORWARDED_RESPONSE_HEADERS = List.of(
            HttpHeaders.CONTENT_TYPE, HttpHeaders.CONTENT_LENGTH, HttpHeaders.CONTENT_RANGE,
            HttpHeaders.ACCEPT_RANGES, HttpHeaders.CACHE_CONTROL, HttpHeaders.ETAG, HttpHeaders.LAST_MODIFIED);

    private final AiClient aiClient;

    public void relay(HttpServletRequest request, HttpServletResponse response, String path, Object... uriVariables) {
        HttpMethod method = HttpMethod.valueOf(request.getMethod());
        aiClient.stream(method, path, forwardedRequestHeaders(request), (statusCode, headers, body) -> {
            response.setStatus(statusCode);
            FORWARDED_RESPONSE_HEADERS.forEach(name -> {
                String value = headers.getFirst(name);
                if (value != null) {
                    response.setHeader(name, value);
                }
            });
            if (method != HttpMethod.HEAD) {
                body.transferTo(response.getOutputStream());
            }
        }, uriVariables);
    }

    private HttpHeaders forwardedRequestHeaders(HttpServletRequest request) {
        HttpHeaders headers = new HttpHeaders();
        FORWARDED_REQUEST_HEADERS.forEach(name -> {
            String value = request.getHeader(name);
            if (value != null) {
                headers.set(name, value);
            }
        });
        return headers;
    }
}
