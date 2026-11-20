package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.service.ExpertSkillService;
import com.amp.whatnext.infra.ai.AiResponse;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.io.IOException;

@RestController
@RequiredArgsConstructor
public class ExpertSkillController {
    private final ExpertSkillService expertSkillService;

    @GetMapping("/api/expert/skills")
    public ResponseEntity<byte[]> getSkills() {
        return relay(expertSkillService.getSkills());
    }

    @PostMapping(path = "/api/expert/videos", consumes = {"video/mp4", "video/quicktime", "video/webm"})
    public ResponseEntity<byte[]> uploadVideo(
            @RequestParam("skill_id") String skillId,
            @RequestParam(value = "title", required = false) String title,
            @RequestParam(value = "equipment", required = false) String equipment,
            HttpServletRequest request
    ) throws IOException {
        return relay(expertSkillService.uploadVideo(
                skillId, title, equipment, MediaType.parseMediaType(request.getContentType()),
                request.getContentLengthLong(), request.getInputStream()
        ));
    }

    private ResponseEntity<byte[]> relay(AiResponse response) {
        ResponseEntity.BodyBuilder responseBuilder = ResponseEntity.status(response.statusCode());
        if (response.contentType() != null) {
            responseBuilder.header(HttpHeaders.CONTENT_TYPE, response.contentType());
        }
        return responseBuilder.body(response.body());
    }
}
