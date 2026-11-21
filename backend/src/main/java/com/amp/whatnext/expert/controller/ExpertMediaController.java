package com.amp.whatnext.expert.controller;

import com.amp.whatnext.infra.ai.AiMediaRelay;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
public class ExpertMediaController {
    private static final String REFERENCE_IMAGE_PATH = "/api/expert/skills/{skillId}/steps/{stepId}/reference.jpg";

    private final AiMediaRelay aiMediaRelay;

    @GetMapping(REFERENCE_IMAGE_PATH)
    public void getDraftReferenceImage(
            @PathVariable("skillId") String skillId, @PathVariable("stepId") String stepId,
            HttpServletRequest request, HttpServletResponse response) {
        aiMediaRelay.relay(request, response, REFERENCE_IMAGE_PATH, skillId, stepId);
    }
}
