package com.amp.whatnext.infra.ai;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import java.net.SocketTimeoutException;
import java.time.Duration;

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

    private AiResponse relay(RestClient.RequestHeadersSpec<?> request) {
        try {
            return request.exchange((sentRequest, response) -> new AiResponse(
                    response.getStatusCode().value(),
                    response.getHeaders().getFirst(HttpHeaders.CONTENT_TYPE),
                    response.getBody().readAllBytes()
            ));
        } catch (ResourceAccessException exception) {
            ErrorResponseCode code = exception.contains(SocketTimeoutException.class)
                    ? ErrorResponseCode.AI_TIMEOUT
                    : ErrorResponseCode.AI_UNAVAILABLE;
            throw new BaseException(code);
        }
    }
}
