package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.service.ExpertUploadService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/expert/uploads")
public class ExpertUploadController {
    private final ExpertUploadService expertUploadService;

    @PostMapping
    public ResponseEntity<byte[]> startUpload(@RequestBody byte[] body) {
        return expertUploadService.startUpload(body).toResponseEntity();
    }
}
