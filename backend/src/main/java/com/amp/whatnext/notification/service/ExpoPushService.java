package com.amp.whatnext.notification.service;

import com.amp.whatnext.notification.repository.PushTokenRepository;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import tools.jackson.databind.JsonNode;

import java.time.Duration;
import java.util.Map;

@Slf4j
@Service
public class ExpoPushService {
    private final PushTokenRepository pushTokenRepository;
    private final RestClient client;
    private final String sendUrl;

    public ExpoPushService(PushTokenRepository pushTokenRepository,
                           @Value("${notification.expo.send-url:https://exp.host/--/api/v2/push/send}") String sendUrl) {
        this.pushTokenRepository = pushTokenRepository;
        this.sendUrl = sendUrl;
        SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
        requestFactory.setConnectTimeout(Duration.ofSeconds(3));
        requestFactory.setReadTimeout(Duration.ofSeconds(5));
        this.client = RestClient.builder().requestFactory(requestFactory).build();
    }

    public void sendToUser(Long userId, String title, String body, Map<String, String> data) {
        for (String token : pushTokenRepository.findTokensByUserId(userId)) {
            try {
                JsonNode response = client.post()
                        .uri(sendUrl)
                        .contentType(MediaType.APPLICATION_JSON)
                        .accept(MediaType.APPLICATION_JSON)
                        .body(Map.of("to", token, "title", title, "body", body, "data", data))
                        .retrieve()
                        .body(JsonNode.class);
                if (response == null || !"ok".equals(response.path("data").path("status").asString(""))) {
                    log.warn("Expo rejected a push notification for user {}", userId);
                }
            } catch (RestClientException exception) {
                log.warn("Expo push request failed for user {} ({})", userId, exception.getClass().getSimpleName());
            }
        }
    }
}
