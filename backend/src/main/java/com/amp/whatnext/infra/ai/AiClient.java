package com.amp.whatnext.infra.ai;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.SocketTimeoutException;
import java.time.Duration;
import java.util.HashMap;
import java.util.Map;

@Component
public class AiClient {
    public enum Timeout {
        DEFAULT, QUESTION, APPROVAL, UPLOAD
    }

    private final RestClient client;
    private final RestClient questionClient;
    private final RestClient approvalClient;
    private final RestClient uploadClient;
    private final ObjectMapper objectMapper;

    public AiClient(
            @Value("${ai.base-url}") String baseUrl,
            @Value("${ai.access-key}") String accessKey,
            @Value("${ai.connect-timeout}") Duration connectTimeout,
            @Value("${ai.read-timeout}") Duration readTimeout,
            @Value("${ai.question-read-timeout}") Duration questionReadTimeout,
            @Value("${ai.approval-read-timeout}") Duration approvalReadTimeout,
            @Value("${ai.upload-read-timeout}") Duration uploadReadTimeout,
            ObjectMapper objectMapper
    ) {
        this.objectMapper = objectMapper;
        client = createClient(baseUrl, accessKey, connectTimeout, readTimeout);
        questionClient = createClient(baseUrl, accessKey, connectTimeout, questionReadTimeout);
        approvalClient = createClient(baseUrl, accessKey, connectTimeout, approvalReadTimeout);
        uploadClient = createClient(baseUrl, accessKey, connectTimeout, uploadReadTimeout);
    }

    private RestClient createClient(String baseUrl, String accessKey, Duration connectTimeout, Duration readTimeout) {
        SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
        requestFactory.setConnectTimeout(connectTimeout);
        requestFactory.setReadTimeout(readTimeout);

        RestClient.Builder builder = RestClient.builder().baseUrl(baseUrl).requestFactory(requestFactory);
        if (!accessKey.isBlank()) {
            builder.defaultHeader("X-Access-Key", accessKey);
        }
        return builder.build();
    }

    public AiResponse get(String path, Object... uriVariables) {
        return relay(client.get().uri(uri -> uri.path(path).build(uriVariables)));
    }

    public AiResponse postJson(String path, Object body, Object... uriVariables) {
        return postJson(Timeout.DEFAULT, path, body, uriVariables);
    }

    public AiResponse postJson(Timeout timeout, String path, Object body, Object... uriVariables) {
        RestClient selectedClient = switch (timeout) {
            case DEFAULT -> client;
            case QUESTION -> questionClient;
            case APPROVAL -> approvalClient;
            case UPLOAD -> uploadClient;
        };
        return relay(selectedClient.post()
                .uri(uri -> uri.path(path).build(uriVariables))
                .contentType(MediaType.APPLICATION_JSON)
                .body(body));
    }

    public AiResponse postStream(
            String path, Map<String, String> query, MediaType contentType,
            long contentLength, InputStream body
    ) {
        return postStream(path, query, contentType, contentLength, body, Map.of());
    }

    public AiResponse postStream(
            String path, Map<String, String> query, MediaType contentType,
            long contentLength, InputStream body, Map<String, String> pathVariables
    ) {
        RestClient.RequestBodySpec request = uploadClient.post()
                .uri(uri -> {
                    uri.path(path);
                    query.keySet().forEach(name -> uri.queryParam(name, "{" + name + "}"));
                    Map<String, String> uriVariables = new HashMap<>(query);
                    uriVariables.putAll(pathVariables);
                    return uri.build(uriVariables);
                })
                .contentType(contentType);
        if (contentLength >= 0) {
            request.contentLength(contentLength);
        }
        return relay(request.body(output -> body.transferTo(output)));
    }

    private AiResponse relay(RestClient.RequestHeadersSpec<?> request) {
        try {
            return request.exchange((sentRequest, response) -> {
                int status = response.getStatusCode().value();
                return new AiResponse(status, response.getHeaders().getFirst(HttpHeaders.CONTENT_TYPE),
                        checkedBody(status, response.getBody()).readAllBytes());
            });
        } catch (ResourceAccessException exception) {
            throw toBaseException(exception);
        }
    }

    public void stream(
            HttpMethod method, String path, HttpHeaders requestHeaders,
            AiStreamHandler handler, Object... uriVariables
    ) {
        try {
            client.method(method)
                    .uri(uri -> uri.path(path).build(uriVariables))
                    .headers(headers -> headers.addAll(requestHeaders))
                    .exchange((sentRequest, response) -> {
                        int status = response.getStatusCode().value();
                        handler.handle(status, response.getHeaders(), checkedBody(status, response.getBody()));
                        return null;
                    });
        } catch (ResourceAccessException exception) {
            throw toBaseException(exception);
        }
    }

    private InputStream checkedBody(int status, InputStream body) throws IOException {
        if (status != HttpStatus.UNAUTHORIZED.value()) {
            return body;
        }
        byte[] bytes = body.readAllBytes();
        try {
            JsonNode response = objectMapper.readTree(bytes);
            if (response != null && "ACCESS_KEY".equals(response.path("code").asString(""))) {
                throw new BaseException(ErrorResponseCode.AI_UNAVAILABLE);
            }
        } catch (JacksonException ignored) {
        }
        return new ByteArrayInputStream(bytes);
    }

    private BaseException toBaseException(ResourceAccessException exception) {
        ErrorResponseCode code = exception.contains(SocketTimeoutException.class)
                ? ErrorResponseCode.AI_TIMEOUT
                : ErrorResponseCode.AI_UNAVAILABLE;
        return new BaseException(code);
    }
}
