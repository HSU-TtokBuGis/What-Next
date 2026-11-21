package com.amp.whatnext.expert.service;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.infra.ai.AiClient;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;

import java.io.InputStream;
import java.util.Map;

@Service
@RequiredArgsConstructor
public class ExpertUploadService {
    private final AiClient aiClient;
    private final ExpertWorkRecorder expertWorkRecorder;

    public AiResponse startUpload(byte[] body) {
        return aiClient.postJson("/api/expert/uploads", body);
    }

    public AiResponse getUploadStatus(String uploadId) {
        return aiClient.get("/api/expert/uploads/{uploadId}", uploadId);
    }

    public AiResponse completeUpload(AuthUser authUser, String uploadId, byte[] body) {
        AiResponse response = aiClient.postJson(
                AiClient.Timeout.UPLOAD, "/api/expert/uploads/{uploadId}/complete", body, uploadId);
        expertWorkRecorder.recordUpload(authUser, response);
        return response;
    }

    public AiResponse uploadPart(
            String uploadId, String partNumber, MediaType contentType, long contentLength, InputStream body
    ) {
        return aiClient.postStream(
                "/api/expert/uploads/{uploadId}/parts/{partNumber}",
                Map.of(), contentType, contentLength, body,
                Map.of("uploadId", uploadId, "partNumber", partNumber)
        );
    }
}
