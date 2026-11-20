package com.amp.whatnext.performer.controller;

import com.amp.whatnext.infra.ai.AiMediaRelay;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
@RequestMapping(path = "/api/skills/{skillId}", method = {RequestMethod.GET, RequestMethod.HEAD})
public class PerformerMediaController {
    private final AiMediaRelay aiMediaRelay;

    @RequestMapping("/steps/{stepId}/reference.jpg")
    public void getReferenceImage(
            @PathVariable String skillId, @PathVariable String stepId,
            HttpServletRequest request, HttpServletResponse response) {
        aiMediaRelay.relay(request, response, "/api/skills/{skillId}/steps/{stepId}/reference.jpg", skillId, stepId);
    }

    @RequestMapping("/steps/{stepId}/before.jpg")
    public void getBeforeImage(
            @PathVariable String skillId, @PathVariable String stepId,
            HttpServletRequest request, HttpServletResponse response) {
        aiMediaRelay.relay(request, response, "/api/skills/{skillId}/steps/{stepId}/before.jpg", skillId, stepId);
    }

    @RequestMapping("/clip/{clip}")
    public void getLessonClip(
            @PathVariable String skillId, @PathVariable String clip,
            HttpServletRequest request, HttpServletResponse response) {
        aiMediaRelay.relay(request, response, "/api/skills/{skillId}/clip/{clip}", skillId, clip);
    }
}
