package com.amp.whatnext.infra.ai;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import java.io.InputStream;
import java.net.SocketTimeoutException;
import java.time.Duration;
import java.util.Map;

@Component
public class AiClient {
    private final RestClient client;

    public AiClient(
            @Value("${ai.base-url}") String baseUrl,
            @Value("${ai.access-key}") String accessKey,
            @Value("${ai.connect-timeout}") Duration connectTimeout,
            @Value("${ai.read-timeout}") Duration readTimeout
    ) {
        SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
        requestFactory.setConnectTimeout(connectTimeout);
        requestFactory.setReadTimeout(readTimeout);

        RestClient.Builder builder = RestClient.builder().baseUrl(baseUrl).requestFactory(requestFactory);
        if (!accessKey.isBlank()) {
            builder.defaultHeader("X-Access-Key", accessKey);
        }
        this.client = builder.build();
    }

    public AiResponse get(String path, Object... uriVariables) {
        return relay(client.get().uri(uri -> uri.path(path).build(uriVariables)));
    }

    public AiResponse postJson(String path, Object body, Object... uriVariables) {
        return relay(client.post()
                .uri(uri -> uri.path(path).build(uriVariables))
                .contentType(MediaType.APPLICATION_JSON)
                .body(body));
    }

    public AiResponse postStream(
            String path, Map<String, String> query, MediaType contentType,
            long contentLength, InputStream body
    ) {
        RestClient.RequestBodySpec request = client.post()
                .uri(uri -> {
                    uri.path(path);
                    query.keySet().forEach(name -> uri.queryParam(name, "{" + name + "}"));
                    return uri.build(query);
                })
                .contentType(contentType);
        if (contentLength >= 0) {
            request.contentLength(contentLength);
        }
        return relay(request.body(output -> body.transferTo(output)));
    }

    private AiResponse relay(RestClient.RequestHeadersSpec<?> request) {
        try {
            return request.exchange((sentRequest, response) -> new AiResponse(
                    response.getStatusCode().value(),
                    response.getHeaders().getFirst(HttpHeaders.CONTENT_TYPE),
                    response.getBody().readAllBytes()
            ));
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
                        handler.handle(response.getStatusCode().value(), response.getHeaders(), response.getBody());
                        return null;
                    });
        } catch (ResourceAccessException exception) {
            throw toBaseException(exception);
        }
    }

    private BaseException toBaseException(ResourceAccessException exception) {
        ErrorResponseCode code = exception.contains(SocketTimeoutException.class)
                ? ErrorResponseCode.AI_TIMEOUT
                : ErrorResponseCode.AI_UNAVAILABLE;
        return new BaseException(code);
    }
}
