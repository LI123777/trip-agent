import { createRouter, createWebHistory } from 'vue-router'
import Home from './views/Home.vue'
import Result from './views/Result.vue'
import History from './views/History.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: Home },
    { path: '/result/:id', name: 'result', component: Result, props: true },
    { path: '/history', name: 'history', component: History },
  ],
})

export default router
