package com.amp.whatnext.performer.controller;

import com.amp.whatnext.performer.service.PerformerSkillService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
public class PerformerSkillController {
    private final PerformerSkillService performerSkillService;

    @GetMapping("/api/skills")
    public ResponseEntity<byte[]> getSkills() {
        return performerSkillService.getSkills().toResponseEntity();
    }

    @GetMapping("/api/skills/{skillId}")
    public ResponseEntity<byte[]> getSkill(@PathVariable String skillId) {
        return performerSkillService.getSkill(skillId).toResponseEntity();
    }

    @GetMapping("/api/skills/{skillId}/steps/{stepId}")
    public ResponseEntity<byte[]> getStep(@PathVariable String skillId, @PathVariable String stepId) {
        return performerSkillService.getStep(skillId, stepId).toResponseEntity();
    }

    @PostMapping(path = "/api/recognize", consumes = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<byte[]> recognize(@RequestBody byte[] frame) {
        return performerSkillService.recognize(frame).toResponseEntity();
    }
}
