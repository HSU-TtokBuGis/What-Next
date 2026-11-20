package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.service.ExpertSkillService;
import com.amp.whatnext.infra.ai.AiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
public class ExpertSkillController {
    private final ExpertSkillService expertSkillService;

    @GetMapping("/api/expert/skills")
    public ResponseEntity<byte[]> getSkills() {
        AiResponse response = expertSkillService.getSkills();
        ResponseEntity.BodyBuilder responseBuilder = ResponseEntity.status(response.statusCode());
        if (response.contentType() != null) {
            responseBuilder.header(HttpHeaders.CONTENT_TYPE, response.contentType());
        }
        return responseBuilder.body(response.body());
    }
}
